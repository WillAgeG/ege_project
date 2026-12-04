/* Behavioral & bank-integrity smoke test for both `jsc` and `node`. */
(function () {
  "use strict";

  const isNode = typeof require === "function" && typeof process !== "undefined" && !!(process.versions && process.versions.node);
  const _fileTextCache = Object.create(null);
  const readFileText = (p) => {
    if (Object.prototype.hasOwnProperty.call(_fileTextCache, p)) return _fileTextCache[p];
    const txt = isNode ? require("fs").readFileSync(p, "utf8") : read(p);
    _fileTextCache[p] = txt;
    return txt;
  };
  const out = (msg) => (isNode ? console.log(msg) : print(msg));
  const vmRun = isNode ? require("vm").runInThisContext : (code, file) => eval(code);

  function assert(cond, msg) {
    if (!cond) throw new Error("ASSERTION FAILED: " + msg);
  }
  function hasNum(s, n) {
    return s.includes(n) || s.includes(n.replace(/(\d) (?=\d)/g, "$1\u00a0"));
  }

  function installGlobals(opts) {
    opts = opts || {};
    const g = typeof globalThis !== "undefined" ? globalThis : this;
    const elements = new Map();
    const docListeners = {};
    const winListeners = {};
    const lsMap = Object.assign({}, opts.localStorage || {});

    function makeEl(id) {
      const classes = new Set();
      let _html = "";
      let _sheetBody = null;
      let _modalCard = null;
      const el = {
        id: id || "",
        get innerHTML() { return _html; },
        set innerHTML(v) {
          _html = String(v || "");
          _sheetBody = _html.includes("sheet-body") ? { scrollTop: 0 } : null;
          const kindM = /class="[^"]*\bmodal-card\b[^"]*"[^>]*data-sheet-kind="([^"]+)"/.exec(_html);
          _modalCard = _html.includes("modal-card") ? { scrollTop: 0, dataset: { sheetKind: kindM ? kindM[1] : "" } } : null;
        },
        textContent: "",
        value: "",
        hidden: false,
        disabled: false,
        dataset: {},
        style: {},
        scrollTop: 0,
        classList: {
          add(c) { classes.add(c); },
          remove(c) { classes.delete(c); },
          contains(c) { return classes.has(c); },
          toggle(c, force) {
            if (force === undefined) {
              if (classes.has(c)) { classes.delete(c); return false; }
              classes.add(c); return true;
            }
            if (force) classes.add(c);
            else classes.delete(c);
            return !!force;
          }
        },
        focus() {},
        setSelectionRange() {},
        getContext() {
          const ctx = {
            save() {}, restore() {}, clearRect() {}, beginPath() {}, moveTo() {}, lineTo() {},
            stroke() {}, fill() {}, arc() {}, fillRect() {}, fillText() {}, strokeRect() {},
            setLineDash() {}, scale() {}, measureText(s) { return { width: String(s || "").length * 6 }; }
          };
          return ctx;
        },
        getBoundingClientRect() { return { width: 600, height: 200 }; },
        querySelector(sel) {
          if (sel === "span") return this._span || (this._span = { textContent: "" });
          if (sel === ".sheet-body") return _sheetBody;
          if (sel === ".modal-card") return _modalCard;
          return null;
        },
        querySelectorAll() { return []; },
        closest() { return null; }
      };
      return el;
    }

    for (const id of ["main", "side-brand", "side-nav", "side-ta-slot", "side-subjects-wrap", "side-subjects", "side-foot", "top-balance-slot", "top-notifs", "top-notifs-cnt", "top-profile", "top-ta-mode", "side-notifs", "side-notifs-cnt", "tutor-balance-dock", "tabbar", "mobile-drawer-open", "mobile-drawer", "mobile-drawer-backdrop", "toast", "tip", "modal-root", "cookie-banner", "bug-mailto", "mini-chat-dock"]) {
      elements.set(id, makeEl(id));
    }

    function defGlobal(k, v) {
      Object.defineProperty(g, k, { value: v, configurable: true, writable: true, enumerable: true });
    }

    defGlobal("AbortController", function AbortController() {
      const listeners = [];
      this.signal = {
        aborted: false,
        addEventListener(ev, fn) { if (ev === "abort") listeners.push(fn); },
        removeEventListener(ev, fn) {
          const i = listeners.indexOf(fn);
          if (i >= 0) listeners.splice(i, 1);
        }
      };
      this.abort = () => {
        if (this.signal.aborted) return;
        this.signal.aborted = true;
        listeners.slice().forEach((fn) => fn());
      };
    });

    defGlobal("TextDecoder", function TextDecoder() {
      this.decode = function (bytes) {
        if (!bytes) return "";
        if (typeof bytes === "string") return bytes;
        let outStr = "";
        let i = 0;
        while (i < bytes.length) {
          const c = bytes[i++];
          if (c < 128) outStr += String.fromCharCode(c);
          else if (c < 224) outStr += String.fromCharCode(((c & 31) << 6) | (bytes[i++] & 63));
          else if (c < 240) outStr += String.fromCharCode(((c & 15) << 12) | ((bytes[i++] & 63) << 6) | (bytes[i++] & 63));
          else {
            const cp = ((c & 7) << 18) | ((bytes[i++] & 63) << 12) | ((bytes[i++] & 63) << 6) | (bytes[i++] & 63);
            outStr += String.fromCodePoint(cp);
          }
        }
        return outStr;
      };
    });

    defGlobal("TextEncoder", function TextEncoder() {
      this.encode = function (str) {
        const s = unescape(encodeURIComponent(String(str)));
        const arr = new Uint8Array(s.length);
        for (let i = 0; i < s.length; i++) arr[i] = s.charCodeAt(i);
        return arr;
      };
    });

    defGlobal("localStorage", {
      getItem(k) { return Object.prototype.hasOwnProperty.call(lsMap, k) ? lsMap[k] : null; },
      setItem(k, v) { lsMap[k] = String(v); },
      removeItem(k) { delete lsMap[k]; },
      _dump() { return lsMap; }
    });
    if (opts.sessionStorage) {
      const ssMap = opts.sessionStorage;
      defGlobal("sessionStorage", {
        getItem(k) { return Object.prototype.hasOwnProperty.call(ssMap, k) ? ssMap[k] : null; },
        setItem(k, v) { ssMap[k] = String(v); },
        removeItem(k) { delete ssMap[k]; }
      });
    } else {
      try { delete g.sessionStorage; } catch (e) {}
    }

    defGlobal("location", { hash: opts.hash || "", search: opts.search || "", pathname: opts.pathname || "/" });
    defGlobal("history", {
      replaceState(_s, _t, u) {
        if (typeof u === "string") {
          if (u.startsWith("#")) g.location.hash = u;
          else if (!u.includes("?")) g.location.search = "";
        }
      }
    });
    defGlobal("matchMedia", () => ({ matches: false, addEventListener() {} }));
    if (typeof g.clearTimeout === "undefined") defGlobal("clearTimeout", () => {});
    if (typeof g.console === "undefined") defGlobal("console", { log: out, warn() {}, error: out });

    const rootClasses = new Set();
    defGlobal("document", {
      visibilityState: "visible",
      activeElement: null,
      body: makeEl("body"),
      documentElement: {
        dataset: {},
        style: {},
        classList: {
          add(c) { rootClasses.add(c); },
          remove(c) { rootClasses.delete(c); },
          contains(c) { return rootClasses.has(c); },
          toggle(c, force) {
            if (force === undefined) {
              if (rootClasses.has(c)) { rootClasses.delete(c); return false; }
              rootClasses.add(c); return true;
            }
            if (force) rootClasses.add(c);
            else rootClasses.delete(c);
            return !!force;
          }
        }
      },
      querySelector(sel) {
        if (sel && sel[0] === "#") return elements.get(sel.slice(1)) || null;
        return null;
      },
      querySelectorAll(sel) {
        if (sel === ".sync") return [elements.get("side-foot").querySelector("span") ? { dataset: {}, querySelector: () => elements.get("side-foot").querySelector("span") } : null].filter(Boolean);
        return [];
      },
      getElementById(id) { return elements.get(id) || null; },
      addEventListener(ev, fn) { (docListeners[ev] || (docListeners[ev] = [])).push(fn); }
    });

    defGlobal("window", g);
    g.window.scrollTo = () => {};
    g.window.addEventListener = (ev, fn) => { (winListeners[ev] || (winListeners[ev] = [])).push(fn); };
    defGlobal("devicePixelRatio", 1);
    defGlobal("EGE_HOST", opts.host);
    defGlobal("claude", opts.claude);
    defGlobal("fetch", opts.fetch);
    defGlobal("BroadcastChannel", undefined);
    defGlobal("WebSocket", undefined);
    defGlobal("EventSource", undefined);

    return {
      elements,
      lsMap,
      body: g.document.body,
      documentElement: g.document.documentElement,
      location: g.location,
      emitDoc(ev, payload) { (docListeners[ev] || []).forEach((fn) => fn(payload)); }
    };
  }

  function resolveAssetPath(p) {
    if (p.startsWith("ux-ui/") || p.startsWith("tools/") || p.startsWith("frontend/")) return p;
    return "frontend/" + p;
  }

  function loadScripts(paths) {
    const g = typeof globalThis !== "undefined" ? globalThis : this;
    Object.defineProperty(g, "EGE", { value: { subjects: [], tableEdits: [], plan: null, essay: null }, configurable: true, writable: true, enumerable: true });
    for (const p of paths) {
      const diskPath = resolveAssetPath(p);
      vmRun(readFileText(diskPath), diskPath);
    }
  }

  function parseHtmlScripts() {
    const html = readFileText("frontend/index.html");
    const matches = [];
    const re = /<script\s+src="([^"]+)">/g;
    let m;
    while ((m = re.exec(html)) !== null) matches.push(m[1]);
    return matches;
  }

  async function flushMicrotasks(rounds) {
    for (let i = 0; i < (rounds || 8); i++) await Promise.resolve();
  }

  function buildTestServerTutors(count) {
    const total = Math.max(3, Number(count) || 36);
    const sokolova = {
      id: "tut-sokolova",
      name: "Анна Соколова",
      subject: "eng",
      subjects: ["eng"],
      exams: ["ЕГЭ", "ОГЭ"],
      price: 1200,
      marketPrice: 1550,
      minFair: 1000,
      verified: true,
      firstLessonGuarantee: true,
      formats: ["Онлайн"],
      city: "Якутск",
      timezone: "UTC+9",
      rating: 4.9,
      reviewsCount: 34,
      expYears: 7,
      headline: "Эксперт ЕГЭ · 85+",
      sourceChannel: "platform",
      whatsappPhone: "+79142100511",
      telegramHandle: "",
      maxHandle: "",
      bumpedToday: true,
      bio: "Готовлю к ЕГЭ и ОГЭ по английскому языку: эссе, устная часть, ловушки ФИПИ.",
      slots: {
        1: ["14:00", "16:00", "19:00"],
        2: ["10:00", "16:00", "19:00"],
        4: ["12:00", "18:00"],
        5: ["16:00", "19:00"],
        6: ["10:00", "12:00", "14:00", "15:00", "16:00", "18:00"],
        0: ["10:00", "14:00"]
      }
    };
    const nikolaev = {
      id: "tut-nikolaev",
      name: "Илья Николаев",
      subject: "rus",
      subjects: ["rus"],
      exams: ["ОГЭ", "ЕГЭ"],
      price: 900,
      marketPrice: 1150,
      minFair: 800,
      verified: false,
      firstLessonGuarantee: false,
      formats: ["Онлайн", "Очно"],
      city: "Якутск",
      timezone: "UTC+9",
      rating: 4.8,
      reviewsCount: 23,
      expYears: 4,
      headline: "Быстрый рост баллов",
      sourceChannel: "doska_ykt",
      whatsappPhone: "+79142100512",
      telegramHandle: "",
      maxHandle: "",
      bumpedToday: false,
      bio: "Тренируем изложение ОГЭ и тестовую часть ЕГЭ с упором на практику.",
      slots: {
        2: ["14:00", "18:00"],
        3: ["10:00", "16:00", "19:00"],
        5: ["12:00", "18:00"],
        6: ["11:00", "16:00", "19:00"],
        0: ["12:00", "18:00"]
      }
    };
    const volkov = {
      id: "tut-volkov",
      name: "Дмитрий Волков",
      subject: "math",
      subjects: ["math"],
      exams: ["ЕГЭ"],
      price: 1500,
      marketPrice: 1950,
      minFair: 1200,
      verified: true,
      firstLessonGuarantee: true,
      formats: ["Онлайн"],
      city: "Москва",
      timezone: "UTC+3",
      rating: 4.9,
      reviewsCount: 41,
      expYears: 6,
      headline: "Профиль ЕГЭ · 85+",
      sourceChannel: "telegram",
      whatsappPhone: "+79142100513",
      telegramHandle: "",
      maxHandle: "",
      bumpedToday: true,
      bio: "Профильная математика, параметры и геометрия второй части.",
      slots: {
        1: ["16:00", "18:00"],
        3: ["15:00", "19:00"],
        6: ["12:00", "16:00"]
      }
    };
    const list = [sokolova, nikolaev, volkov];
    const subjs = ["bio", "chem", "phys", "soc", "inf", "hist", "lit", "geo", "rus", "math", "eng"];
    const sources = ["doska_ykt", "telegram", "whatsapp", "max"];
    for (let i = 3; i < total; i++) {
      const price = 900 + (i % 5) * 100;
      const isMoscow = i % 3 === 0;
      list.push({
        id: "tut-srv-" + (i + 1),
        name: "Преподаватель " + (i + 1),
        subject: subjs[i % subjs.length],
        subjects: [subjs[i % subjs.length]],
        exams: ["ЕГЭ", "ОГЭ"],
        price,
        marketPrice: Math.round((price * 1.3) / 50) * 50,
        minFair: Math.max(400, price - 150),
        verified: i % 2 === 0,
        firstLessonGuarantee: i % 3 !== 0,
        formats: ["Онлайн"],
        city: isMoscow ? "Москва" : "Якутск",
        timezone: isMoscow ? "UTC+3" : "UTC+9",
        rating: 4.7 + ((i % 3) * 0.1),
        reviewsCount: 10 + i,
        expYears: 3 + (i % 6),
        headline: "Индивидуальная программа",
        sourceChannel: sources[i % sources.length],
        whatsappPhone: "+79142100" + String(200 + i),
        telegramHandle: "",
        maxHandle: "",
        bumpedToday: i % 4 === 0,
        bio: "Разбор сложных заданий экзамена и регулярная практика.",
        slots: { 1: ["14:00", "18:00"], 3: ["16:00", "19:00"], 6: ["11:00", "15:00"] }
      });
    }
    return list;
  }

  function buildTestTutorCabinetMarketState(overrides) {
    overrides = overrides || {};
    const profile = Object.assign({
      id: "tut-srv-main",
      name: "Анна Соколова",
      headline: "Эксперт ЕГЭ",
      subject: "bio",
      subjects: ["bio"],
      exams: ["ЕГЭ", "ОГЭ"],
      formats: ["Онлайн"],
      city: "Якутск",
      timezone: "UTC+9",
      price: 1200,
      minFair: 1000,
      firstLessonGuarantee: true,
      verified: true,
      published: true,
      whatsappPhone: "+79142100511",
      telegramHandle: "@anna_srv_ege",
      slots: { 1: ["14:00", "16:00", "19:00"], 3: ["16:00", "18:00"], 6: ["10:00", "14:00"] }
    }, overrides.tutor || {});
    const bookings = Array.isArray(overrides.bookings) ? overrides.bookings : [
      {
        id: "req-srv-1",
        tutorId: profile.id,
        tutorName: profile.name,
        studentUserId: 501,
        studentName: "Алина С.",
        subject: "bio",
        subjectName: "Биология",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dow: "6",
        dayLabel: "Сб, 14 нояб.",
        hour: "16:00",
        offerPrice: 1100,
        counterPrice: 1100,
        tutorPrice: 1200,
        marketPrice: 1550,
        payout: 1034,
        reserved: 0,
        escrowStatus: "none",
        paid: false,
        note: "Нужен разбор второй части ФИПИ: митоз, мейоз и задачи по генетике №28.",
        whatsapp: "+7 (914) 210-05-21",
        telegram: "@alina_srv",
        maxHandle: "alina_srv",
        status: "pending",
        createdAt: "2026-11-22T12:00:00Z"
      },
      {
        id: "req-srv-2",
        tutorId: profile.id,
        tutorName: profile.name,
        studentUserId: 502,
        studentName: "Тимур К.",
        subject: "chem",
        subjectName: "Химия",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dow: "0",
        dayLabel: "Вс, 15 нояб.",
        hour: "14:00",
        offerPrice: 1500,
        counterPrice: 1500,
        tutorPrice: 1200,
        marketPrice: 1400,
        payout: 1410,
        reserved: 0,
        escrowStatus: "none",
        paid: false,
        note: "Готов доплатить за быстрый интенсив по сложной задаче №34.",
        whatsapp: "+7 (914) 210-05-13",
        telegram: "@timur_chem",
        status: "pending",
        createdAt: "2026-11-22T11:00:00Z"
      },
      {
        id: "req-srv-3",
        tutorId: profile.id,
        tutorName: profile.name,
        studentUserId: 503,
        studentName: "Дарья В.",
        subject: "rus",
        subjectName: "Русский язык",
        exam: "ОГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dow: "1",
        dayLabel: "Пн, 16 нояб.",
        hour: "18:00",
        offerPrice: 1200,
        counterPrice: 1200,
        finalPrice: 1200,
        tutorPrice: 1200,
        marketPrice: 1450,
        payout: 1128,
        reserved: 1200,
        escrowStatus: "frozen",
        paid: true,
        status: "accepted",
        whatsapp: "+7 (914) 210-05-12",
        telegram: "+7 (914) 210-05-12",
        schedulePlan: {
          status: "sent_to_tutor",
          dows: [3, 4],
          hour: "16:00",
          weekly: true,
          botText: "в 16:00 в среду и четверг каждую неделю"
        },
        createdAt: "2026-11-21T10:00:00Z"
      },
      {
        id: "req-srv-4",
        tutorId: profile.id,
        tutorName: profile.name,
        studentUserId: 504,
        studentName: "Елена М.",
        subject: "bio",
        subjectName: "Биология",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dow: "3",
        dayLabel: "Октябрь 2026",
        hour: "15:00",
        offerPrice: 1200,
        finalPrice: 1200,
        tutorPrice: 1200,
        payout: 20304,
        reserved: 1200,
        escrowStatus: "released",
        paid: true,
        status: "completed",
        whatsapp: "+7 (914) 210-05-14",
        telegram: "@elena_med",
        createdAt: "2026-10-15T10:00:00Z"
      }
    ];
    return Object.assign({
      ok: true,
      tutorId: profile.id,
      tutorInn: "",
      npdVerified: false,
      earnedNetRub: 12000,
      earned30dNetRub: 8000,
      frozenNetRub: 1128,
      depositedRub: 0,
      withdrawnRub: 4500,
      availableRub: 7500,
      completedLessonsCount: 10,
      completedLessons30dCount: 6,
      minPayoutRub: 500,
      payouts: [
        { id: "out-srv-1", amountRub: 4500, method: "sbp", status: "succeeded", bank: "Сбербанк", createdAt: "2026-11-20T10:00:00Z" }
      ],
      profiles: [profile],
      tutor: profile,
      bookings
    }, overrides);
  }

  async function main() {
    const scripts = parseHtmlScripts();
    assert(scripts.length >= 30 && scripts.includes("core/api.js") && !scripts.includes("views/admin.js") && scripts[scripts.length - 1] === "app.js", "expected index.html scripts including core/api.js and excluding removed views/admin.js");
    const dataScripts = scripts.filter((s) => s !== "app.js");

    // 1. Проверка банка и режима локального браузера (включая чтение legacy-ключа)
    const env1 = installGlobals({
      localStorage: {
        "put-v-medicinu:v1": JSON.stringify({
          profile: { name: "Саша", exists: true, targets: { bio: 80, chem: 75, rus: 85 } }
        })
      }
    });
    loadScripts(dataScripts);
    const bank = globalThis.EGE.loadBank();
    assert(Object.keys(bank.SUBJ).length === 3, "expected 3 subjects (bio, rus, chem)");
    assert(Object.keys(bank.TOPICS).length > 30, "expected many topics");
    assert(Object.keys(bank.QS).length > 100, "expected loaded question bank");

    vmRun(readFileText("tools/bank-tools.js"), "tools/bank-tools.js");
    const report = globalThis.EGE.bankTools.checkBank(bank);
    const badSelfTest = globalThis.EGE.bankTools.selfTest(bank);
    const bankErrors = report.issues.filter((x) => x.lv === "error");
    const bankWarns = report.issues.filter((x) => x.lv === "warn");
    assert(bankErrors.length === 0, "expected 0 checkBank errors: " + JSON.stringify(bankErrors));
    assert(bankWarns.length === 0, "expected 0 checkBank warnings: " + JSON.stringify(bankWarns));
    assert(badSelfTest.length === 0, "expected 0 bankTools selfTest issues: " + JSON.stringify(badSelfTest));

    for (const sid of Object.keys(bank.SUBJ)) {
      for (const t of bank.SUBJ[sid].topicList) {
        for (const q of t.q) {
          if (q.t !== "match") continue;
          assert(new Set(q.l.map((x) => String(x).trim().toLowerCase())).size === q.l.length, "duplicate left match labels in " + sid + "/" + t.id);
          assert(new Set(q.r.map((x) => String(x).trim().toLowerCase())).size === q.r.length, "duplicate right match labels in " + sid + "/" + t.id);
        }
      }
    }
    for (const q of bank.TOPICS["c5-1"].q) {
      if (String(q.q).includes("упарили")) {
        const w = parseFloat(String(q.a[0]).replace(",", "."));
        assert(w > 0 && w <= 55, "expected realistic c5-1 evaporation concentration <= 55%, got " + q.a[0]);
      }
    }
    const rusSlot22 = bank.SUBJ.rus.variant.slots.find((sl) => sl.n === 22);
    const rusSlots23_26 = bank.SUBJ.rus.variant.slots.find((sl) => Array.isArray(sl.n) && sl.n.join(",") === "23,24,25,26");
    assert(rusSlot22 && rusSlot22.topic === "r5-1", "expected Russian variant slot 22 mapped to r5-1");
    assert(rusSlots23_26 && rusSlots23_26.topic === "r0-2", "expected Russian variant slots 23-26 mapped to r0-2");
    assert(bank.SUBJ.rus.variant.two.includes(22), "expected Russian #22 worth 2 primary points");
    const r51Ege = bank.TOPICS["r5-1"].q.filter((q) => q.ege);
    assert(r51Ege.length >= 6 && r51Ege.every((q) => q.t === "match" && q.l.length === 5 && q.r.length === 9), "expected authentic 5-row ege #22 questions in r5-1");
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    const main1 = env1.elements.get("main").innerHTML;
    assert(env1.elements.get("side-foot").innerHTML.includes("Саша") && main1.includes("tc-tg-rail") && !main1.includes("comm-head-seg") && !main1.includes("Общение ·"), "local legacy migration home check failed");
    assert(main1.includes("Данные сохраняются только в этом браузере"), "local notice missing");
    assert(!!env1.lsMap["vektor-ege:v1"], "expected new localStorage key written");
    assert(!env1.lsMap["put-v-medicinu:v1"], "expected legacy localStorage key cleaned up");

    // 2. Проверка бэкенд-режима: неавторизованный старт -> регистрация с миграцией -> ИИ стрим -> выход
    const serverDocs = {};
    const requests = [];
    const env2PhoneSends = [];
    const enc = new (installGlobals({}).TextEncoder || globalThis.TextEncoder)();
    let authedUser = null;

    const env2 = installGlobals({
      host: { backend: true },
      localStorage: {
        "vektor-ege:v1": JSON.stringify({
          profile: { name: "Оля", exists: true, targets: { bio: 88, chem: 82, rus: 90 } }
        })
      },
      fetch: async (url, init) => {
        init = init || {};
        requests.push({ url, method: init.method || "GET", body: init.body || null });
        const mkRes = (status, jsonObj) => ({
          ok: status >= 200 && status < 300,
          status,
          headers: { get: () => "application/json" },
          json: async () => jsonObj
        });
        if (url === "/api/me") {
          return mkRes(200, {
            user: authedUser,
            ai: { enabled: true, provider: "gemini" },
            inviteRequired: true,
            providers: { local: true, phone: true, google: true, telegram: false }
          });
        }
        if (url === "/api/auth/phone/send") {
          const body = JSON.parse(init.body);
          if (body.mode === "register" && body.inviteCode !== "MED") {
            return mkRes(403, { detail: { code: "invalid_invite", message: "Неверный код приглашения." } });
          }
          env2PhoneSends.push({ phone: body.phone, channel: body.channel || "wa", resend: Boolean(body.resend) });
          return mkRes(200, {
            ok: true,
            phone: body.phone,
            channel: body.channel || "wa",
            channelName: body.channel === "tg" ? "Telegram" : "WhatsApp"
          });
        }
        if (url === "/api/auth/phone/verify") {
          const body = JSON.parse(init.body);
          if (body.code !== "4829" && body.code !== "7391") {
            return mkRes(400, { detail: { code: "invalid_code", message: "Неверный код подтверждения. Проверьте сообщение в WhatsApp или Telegram." } });
          }
          authedUser = {
            id: 7,
            username: "u_0511",
            displayName: body.phone || "+7 (914) 210-05-11",
            email: null,
            authProvider: body.authProvider || "phone",
            role: body.role || "student"
          };
          return mkRes(200, { user: authedUser, phone: body.phone, channel: body.channel || "wa" });
        }
        if (url === "/api/auth/logout") {
          authedUser = null;
          return mkRes(200, { ok: true });
        }
        if (url.startsWith("/api/docs/")) {
          if (!authedUser) return mkRes(401, { detail: { code: "session_expired", message: "Нужно войти" } });
          const docName = decodeURIComponent(url.slice("/api/docs/".length));
          const method = init.method || "GET";
          if (method === "PUT") serverDocs[docName] = JSON.parse(init.body);
          else if (method === "PATCH") serverDocs[docName] = Object.assign({}, serverDocs[docName] || {}, JSON.parse(init.body));
          return mkRes(200, { ok: true });
        }
        if (url === "/api/docs") {
          if (!authedUser) return mkRes(401, { detail: { code: "session_expired", message: "Нужно войти" } });
          return mkRes(200, { docs: serverDocs });
        }
        if (url === "/api/ai") {
          const payload = JSON.parse(init.body);
          if (payload.mode === "json") {
            return mkRes(200, { data: [{ t: "single", q: "Вопрос?", o: ["А", "Б", "В", "Г"], a: 0, e: "Пояснение" }] });
          }
          const sseBytes = [
            enc.encode('data: {"delta":"Осмос — "}\n\n'),
            enc.encode('data: {"delta":"это диффузия воды."}\n\n'),
            enc.encode('data: {"done":true}\n\n')
          ];
          let idx = 0;
          return {
            ok: true,
            status: 200,
            headers: { get: () => "text/event-stream" },
            body: {
              getReader() {
                return {
                  cancel() {},
                  async read() {
                    if (idx < sseBytes.length) return { value: sseBytes[idx++], done: false };
                    return { value: undefined, done: true };
                  }
                };
              }
            }
          };
        }
        if (url === "/api/tutor-applications" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          return mkRes(200, { ok: true, application: Object.assign({ id: "tapp-env5-1", status: "new" }, b) });
        }
        return mkRes(404, { detail: "not found" });
      }
    });

    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(20);
    const homePreLogin = env2.elements.get("main").innerHTML;
    assert(env2.body.dataset.auth === "1", "expected auth gate body flag before login");
    assert(readFileText("frontend/index.html").includes("family=Google+Sans:") && readFileText("ux-ui/styles/base.css").includes('"Google Sans", "Onest"'), "expected Google Sans Cyrillic font + Onest geometric fallback loaded for Вектор wordmark");
    assert(homePreLogin.includes("Вектор") && homePreLogin.includes("brand-wordmark") && homePreLogin.includes("brand-mark"), "expected new brand name and SVG logo on auth screen");
    assert(
      readFileText("ux-ui/styles/base.css").includes("@keyframes vektorLogoIdleSpin") &&
      readFileText("ux-ui/styles/base.css").includes("vektorLogoIdleSpin 11.85s"),
      "expected rare single idle spin animation on .brand-mark svg"
    );
    assert(!homePreLogin.includes("Тесты бесплатно") && !homePreLogin.includes("Начать тесты ЕГЭ бесплатно") && !homePreLogin.includes("Открыть тренажёр ЕГЭ без оплаты"), "should not show free tests CTAs on landing");
    assert(!homePreLogin.includes('data-f="auth"') && !homePreLogin.includes("Продолжить без аккаунта"), "should not embed inline login card or guest link on landing");
    assert(homePreLogin.includes('data-a="auth-modal-open"') && homePreLogin.includes("Войти"), "expected single Войти modal trigger on landing");
    assert(
      homePreLogin.includes('href="/student?auth=register" data-a="auth-register-open" data-role="student"') &&
      homePreLogin.includes("Для ученика") &&
      homePreLogin.includes('href="/tutor?auth=register" data-a="auth-register-open" data-role="tutor"') &&
      homePreLogin.includes("Для преподавателя"),
      "expected Для ученика and Для преподавателя header links to point to role registration"
    );
    assert(!homePreLogin.includes("Путь в медицину") && !homePreLogin.includes("СВФУ"), "should not show old medical branding");
    assert(!homePreLogin.includes("Давай настроим подготовку"), "should not show onboarding before login on backend");

    // Кнопка «Войти» открывает модалку авторизации без логина/пароля (Google, Telegram + телефон)
    const mktAuthCss = readFileText("frontend/styles/marketplace.css");
    assert(
      mktAuthCss.includes(".modal-card.sheet-modal.is-auth-sheet") &&
      !mktAuthCss.includes(".auth-modal-shell {\n  width: min(480px, 100%)") &&
      mktAuthCss.includes("box-shadow: none"),
      "expected centered .is-auth-sheet without 480px inner-shadow skew in marketplace.css"
    );
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "auth-modal-open" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const modalPre = env2.elements.get("modal-root").innerHTML;
    assert(
      modalPre.includes("Продолжить через Google") &&
      modalPre.includes("Продолжить через Telegram") &&
      modalPre.includes("Вход в аккаунт") &&
      modalPre.includes('id="auth-phone"') &&
      modalPre.includes('data-a="auth-channel"') &&
      !modalPre.includes('name="username"') &&
      !modalPre.includes('name="password"') &&
      !modalPre.includes('name="password2"'),
      "expected Google + Telegram OAuth buttons and passwordless phone form in login modal"
    );

    // Переключаемся на регистрацию (только телефон + Google/Telegram, без логина/пароля)
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "auth-tab", tab: "register" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const regHtml = env2.elements.get("modal-root").innerHTML;
    assert(
      regHtml.includes("Продолжить через Google") &&
      regHtml.includes("Продолжить через Telegram") &&
      regHtml.includes('id="auth-phone"') &&
      regHtml.includes("WhatsApp") &&
      regHtml.includes("Telegram") &&
      !regHtml.includes('name="username"') &&
      !regHtml.includes('name="password"') &&
      !regHtml.includes('name="password2"'),
      "expected passwordless phone registration with Google and Telegram options"
    );
    assert(regHtml.includes("Код приглашения"), "expected invite code field on register tab");
    assert(!regHtml.includes("Перенести текущий прогресс") && !regHtml.includes('id="auth-migrate"'), "expected local migration checkbox removed");

    // Выбираем Telegram и проверяем маску телефона +7 (914) 210-05-11
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "auth-channel", v: "tg" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(4);
    assert(env2.elements.get("modal-root").innerHTML.includes("Получить код в Telegram"), "expected Telegram CTA label after selecting Telegram");
    const authPhoneInp = { id: "auth-phone", value: "9142100511", dataset: { phoneScope: "auth-phone", d: "auth.phone" } };
    env2.emitDoc("input", { target: authPhoneInp });
    assert(authPhoneInp.value === "+7 (914) 210-05-11", `expected RU auth phone mask, got ${authPhoneInp.value}`);

    // Ошибочный код инвайта не падает и показывает ошибку
    env2.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: {
            phone: { value: authPhoneInp.value },
            invite: { value: "BAD" },
            migrate: { checked: true }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(15);
    assert(env2.elements.get("modal-root").innerHTML.includes("Неверный код приглашения"), "expected invite error rendered");

    // Верная регистрация -> отправка кода в Telegram -> ввод неверного кода -> ввод 4829 -> миграция + профиль Оли
    env2.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: {
            phone: { value: authPhoneInp.value },
            invite: { value: "MED" },
            migrate: { checked: true }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(15);

    const regOtpHtml = env2.elements.get("modal-root").innerHTML;
    assert(
      regOtpHtml.includes("is-contact-verify-sheet") &&
      regOtpHtml.includes("otp-4-grid") &&
      regOtpHtml.includes("Код в Telegram") &&
      regOtpHtml.includes("Verification Codes") &&
      regOtpHtml.includes('data-a="cv-switch-channel"') &&
      regOtpHtml.includes('id="cv-d0"') &&
      regOtpHtml.includes('id="cv-d3"') &&
      regOtpHtml.includes("+7 (914) 210-05-11") &&
      !regOtpHtml.includes("4829") &&
      !regOtpHtml.includes("cv-demo-push") &&
      !regOtpHtml.includes('data-a="cv-autofill"') &&
      env2PhoneSends.length === 1,
      "expected 4-digit Telegram OTP screen with switch-to-WhatsApp option after phone submission"
    );

    // Повторная отправка кода: 1-й раз 20 с -> 2-й раз 1:00 -> 3-й раз снова 1:00 (таймер на кнопке #cv-check-btn)
    const origDateNow = Date.now;
    let fakeNowOffset = 0;
    let activeExpectedCode = "4829";
    try {
      Date.now = () => origDateNow() + fakeNowOffset;
      env2.emitDoc("click", {
        target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "cv-resend" }, disabled: false } : null },
        preventDefault() {}
      });
      await flushMicrotasks(10);
      const r1Html = env2.elements.get("modal-root").innerHTML;
      assert(
        r1Html.includes('id="cv-btn-timer"') &&
        (r1Html.includes(">0:20<") || r1Html.includes(">0:19<")) &&
        r1Html.includes('id="cv-resend-wait"') &&
        r1Html.includes("disabled>Повтор через") &&
        env2PhoneSends.length === 2 &&
        env2PhoneSends[1].resend === true &&
        !r1Html.includes("7391"),
        "expected 1st cv-resend click to show 0:20 countdown timer inside #cv-check-btn and lock resend link"
      );

      // Повторный клик во время кулдауна игнорируется
      env2.emitDoc("click", {
        target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "cv-resend" }, disabled: false } : null },
        preventDefault() {}
      });
      await flushMicrotasks(6);
      assert(
        env2PhoneSends.length === 2 &&
        (env2.elements.get("modal-root").innerHTML.includes(">0:20<") || env2.elements.get("modal-root").innerHTML.includes(">0:19<")),
        "expected cv-resend click during active 20s cooldown to be ignored"
      );

      // Проматываем >20 с -> 2-й клик ставит 1:00 (1 минуту)
      fakeNowOffset += 21000;
      env2.emitDoc("click", {
        target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "cv-resend" }, disabled: false } : null },
        preventDefault() {}
      });
      await flushMicrotasks(10);
      const r2Html = env2.elements.get("modal-root").innerHTML;
      assert(
        env2PhoneSends.length === 3 &&
        r2Html.includes('id="cv-btn-timer"') &&
        (r2Html.includes(">1:00<") || r2Html.includes(">0:59<")),
        "expected 2nd cv-resend click to set 1:00 countdown timer inside #cv-check-btn"
      );

      // Проматываем >60 с -> 3-й клик снова ставит 1:00 (1 минуту)
      fakeNowOffset += 61000;
      env2.emitDoc("click", {
        target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "cv-resend" }, disabled: false } : null },
        preventDefault() {}
      });
      await flushMicrotasks(10);
      const r3Html = env2.elements.get("modal-root").innerHTML;
      assert(
        env2PhoneSends.length === 4 &&
        r3Html.includes('id="cv-btn-timer"') &&
        (r3Html.includes(">1:00<") || r3Html.includes(">0:59<")),
        "expected 3rd cv-resend click to keep 1:00 countdown timer inside #cv-check-btn"
      );
      activeExpectedCode = "7391";
    } finally {
      Date.now = origDateNow;
    }

    env2.emitDoc("submit", {
      target: { closest: () => ({ dataset: { f: "contact-verify-check" }, elements: { d0: { value: "0" }, d1: { value: "0" }, d2: { value: "0" }, d3: { value: "0" } } }) },
      preventDefault() {}
    });
    await flushMicrotasks(12);
    assert(env2.elements.get("modal-root").innerHTML.includes("Неверный код подтверждения"), "expected wrong 4-digit messenger code to be rejected");
    env2.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "contact-verify-check" },
          elements: {
            d0: { value: activeExpectedCode[0] },
            d1: { value: activeExpectedCode[1] },
            d2: { value: activeExpectedCode[2] },
            d3: { value: activeExpectedCode[3] }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(30);
    assert(authedUser && authedUser.username === "u_0511", "expected authenticated user via phone OTP");
    assert(!env2.body.dataset.auth, "expected auth gate flag cleared after phone verification");
    assert(serverDocs.profile && serverDocs.profile.name === "Оля", "expected migrated profile on server");
    assert(!env2.lsMap["vektor-ege:v1"], "expected localStorage cleared after migration");
    const homeAuthed = env2.elements.get("main").innerHTML;
    assert(homeAuthed.includes("tc-tg-rail") && !homeAuthed.includes("comm-head-seg") && !homeAuthed.includes("Общение ·") && !homeAuthed.includes("Чаты с преподавателями, отклики"), "expected student home without header after login");
    assert(!homeAuthed.includes("Лечебное дело") && !homeAuthed.includes("СВФУ"), "expected universal 3-subject copy without medical uni");
    assert(env2.elements.get("side-foot").innerHTML.includes("Оля"), "expected sidebar user name");
    assert(
      env2.elements.get("modal-root").innerHTML.includes("Выберите рабочий режим"),
      "expected valid 4-digit code for new user to replace OTP sheet with workspace onboarding modal"
    );
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "ws-mode-pick", mode: "student" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(6);
    assert(
      !env2.elements.get("modal-root").innerHTML.trim(),
      "expected picking student mode to close workspace onboarding modal"
    );

    // Устаревший роут tutor даже после входа с активным ИИ редиректит в «Курсы» без «Учёбы» и «Справочника»
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "go", v: "tutor" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const tutorRedirectHtml = env2.elements.get("main").innerHTML;
    assert(
      tutorRedirectHtml.includes('id="ta-course-builder"') &&
      !tutorRedirectHtml.includes('id="guide-q"') &&
      !tutorRedirectHtml.includes("Справочник") &&
      !env2.elements.get("side-nav").innerHTML.includes("Учёба") &&
      !env2.elements.get("side-nav").innerHTML.includes("Справочник") &&
      !env2.elements.get("tabbar").innerHTML.includes("Учёба") &&
      !env2.elements.get("tabbar").innerHTML.includes("Справочник"),
      "expected authenticated go('tutor') to redirect to Курсы (#ta-course-builder) without Учёба or Справочник"
    );

    // Выход
    env2.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset: { a: "auth-logout" }, disabled: false } : null },
      preventDefault() {}
    });
    await flushMicrotasks(15);
    assert(authedUser === null, "expected user logged out");
    assert(env2.body.dataset.auth === "1", "expected auth gate restored after logout");
    assert(requests.some((r) => r.url === "/api/auth/logout"), "expected logout API call");

    // 3. Проверка сохранённого режима claude.ai
    let claudeSnapCb = null;
    const env3 = installGlobals({
      claude: {
        use: async (cap) => {
          if (cap === "user") return { id: async () => "u-123", me: async () => ({ name: "Анна Тест", isOwner: false }) };
          if (cap === "db") return {
            doc: () => ({ get: async () => ({ exists: true }), set: async () => {}, update: async () => {} }),
            collection: () => ({ onSnapshot: (cb) => { claudeSnapCb = cb; } })
          };
          if (cap === "sample") return async () => ({ text: "ok" });
          return null;
        }
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(20);
    assert(typeof claudeSnapCb === "function", "expected claude onSnapshot subscription");
    claudeSnapCb({ metadata: { fromCache: false }, docs: [{ id: "profile", data: () => ({ name: "Анна", exists: true }) }] });
    await flushMicrotasks(10);
    assert(env3.elements.get("side-foot").innerHTML.includes("Анна") && env3.elements.get("main").innerHTML.includes("tc-tg-rail"), "expected claude mode working");

    // 4. Проверка онбординга без повторного вопроса имени + адаптивного плана
    const planServerDocs = {};
    let planUser = null;
    const deepMerge = (dst, src) => {
      const out = Object.assign({}, dst || {});
      for (const k of Object.keys(src || {})) {
        const v = src[k];
        if (v === null) delete out[k];
        else if (v && typeof v === "object" && !Array.isArray(v)) out[k] = deepMerge(out[k], v);
        else out[k] = v;
      }
      return out;
    };
    const env4Tutors = buildTestServerTutors(12);
    let env4WalletRub = 0;
    let env4InitialPaid = false;
    const env4Cards = [];
    const env4Bookings = [];
    let env4IntentSeq = 0;
    const env4Intents = {};
    const env4 = installGlobals({
      host: { backend: true },
      localStorage: {},
      fetch: async (url, init) => {
        init = init || {};
        const mkRes = (status, jsonObj) => ({ ok: status >= 200 && status < 300, status, headers: { get: () => "application/json" }, json: async () => jsonObj });
        if (url === "/api/me") return mkRes(200, { user: planUser, ai: { enabled: false }, inviteRequired: false, providers: { local: true, phone: true, google: false, telegram: false }, payments: { provider: "tbank", enabled: true, tbankEnabled: true, receiptEnabled: false } });
        if (url === "/api/auth/phone/send") {
          const b = JSON.parse(init.body);
          return mkRes(200, { ok: true, phone: b.phone, channel: b.channel || "wa" });
        }
        if (url === "/api/auth/phone/verify") {
          const b = JSON.parse(init.body);
          planUser = { id: 9, username: "u_0001", displayName: b.phone || "+7 (914) 210-00-01", authProvider: b.authProvider || "phone", role: b.role || "student" };
          return mkRes(200, { user: planUser });
        }
        if (url.startsWith("/api/tutors")) return mkRes(200, { ok: true, tutors: env4Tutors });
        if (url === "/api/market/state") {
          return mkRes(200, {
            ok: true,
            authenticated: Boolean(planUser),
            wallet: { balanceRub: env4WalletRub, frozenRub: 0, initialPaid: env4InitialPaid, savedCards: env4Cards },
            bookings: env4Bookings,
            contacts: {},
            disputes: [],
            tutors: env4Tutors,
            leads: [],
            directions: [],
            reviewsSummary: {}
          });
        }
        if (url === "/api/wallet/cards" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          env4Cards.unshift(b);
          return mkRes(200, { ok: true, savedCards: env4Cards });
        }
        if (url === "/api/payments/topup" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          const amt = Number(b.amount) || 0;
          const iid = "pi-env4-" + (++env4IntentSeq);
          const intent = { id: iid, amountRub: amt, status: "pending", method: b.method || "sbp", planId: b.planId || "trial5k" };
          env4Intents[iid] = intent;
          if (b.method === "sbp") {
            return mkRes(200, { ok: true, mode: "qr", sandbox: true, localMock: true, intent });
          }
          intent.status = "succeeded";
          env4WalletRub += amt;
          if (env4WalletRub >= 490) env4InitialPaid = true;
          return mkRes(200, { ok: true, mode: "instant", intent, wallet: { balanceRub: env4WalletRub, initialPaid: env4InitialPaid, planId: "trial5k" } });
        }
        if (url === "/api/payments/tbank/sandbox/simulate" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          const intent = env4Intents[b.orderId] || { id: b.orderId, amountRub: 6500, status: "pending" };
          intent.status = "succeeded";
          env4WalletRub += Number(intent.amountRub) || 0;
          if (env4WalletRub >= 490) env4InitialPaid = true;
          return mkRes(200, { ok: true, intent, wallet: { balanceRub: env4WalletRub, initialPaid: env4InitialPaid, planId: "trial5k" } });
        }
        if (url.startsWith("/api/payments/intents/")) {
          const iid = decodeURIComponent(url.slice("/api/payments/intents/".length));
          const intent = env4Intents[iid] || { id: iid, amountRub: 0, status: "succeeded" };
          return mkRes(200, { ok: true, intent, wallet: { balanceRub: env4WalletRub, initialPaid: env4InitialPaid, planId: "trial5k" } });
        }
        if (url === "/api/bookings" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          const price = Number(b.offerPrice) || 0;
          env4WalletRub = Math.max(0, env4WalletRub - price);
          const bk = Object.assign({ id: "bk-env4-" + (env4Bookings.length + 1), status: "pending", reserved: price }, b);
          env4Bookings.unshift(bk);
          return mkRes(200, { ok: true, booking: bk, wallet: { balanceRub: env4WalletRub, frozenRub: price, initialPaid: env4InitialPaid } });
        }
        if (url === "/api/docs") return mkRes(200, { docs: planServerDocs });
        if (url.startsWith("/api/docs/")) {
          const docName = decodeURIComponent(url.slice("/api/docs/".length));
          const method = init.method || "GET";
          if (method === "PUT") planServerDocs[docName] = JSON.parse(init.body);
          else if (method === "PATCH") planServerDocs[docName] = deepMerge(planServerDocs[docName], JSON.parse(init.body));
          return mkRes(200, { ok: true });
        }
        if (url === "/api/tutor-applications" && (init.method || "GET") === "POST") {
          const b = JSON.parse(init.body || "{}");
          return mkRes(200, { ok: true, application: Object.assign({ id: "tapp-env5-1", status: "new" }, b) });
        }
        return mkRes(404, { detail: "not found" });
      }
    });
    const clickAction = (env, dataset) => env.emitDoc("click", {
      target: { closest: (sel) => sel === "[data-a]" ? { dataset, disabled: false } : null },
      preventDefault() {}
    });
    const completeActiveQuiz = async (env) => {
      for (let guard = 0; guard < 30; guard++) {
        const html = env.elements.get("main").innerHTML;
        if (html.includes('<div class="eyebrow">Итоги · ')) return html;
        if (guard === 0) {
          if (html.includes('id="ans"')) env.emitDoc("input", { target: { id: "ans", value: "тест", dataset: {} } });
          else if (html.includes('id="self-text"')) env.emitDoc("input", { target: { id: "self-text", value: "ответ", dataset: {} } });
          else if (html.includes('data-a="pick"')) {
            const m = /data-a="pick"\s+data-i="(\d+)"/.exec(html);
            if (m) clickAction(env, { a: "pick", i: m[1] });
          } else if (html.includes('data-a="match"')) {
            const seenL = new Set();
            const re = /data-a="match"\s+data-l="(\d+)"\s+data-r="0"/g;
            let m;
            while ((m = re.exec(html)) !== null) {
              if (!seenL.has(m[1])) { seenL.add(m[1]); clickAction(env, { a: "match", l: m[1], r: "0" }); }
            }
          } else if (html.includes('data-a="ord"')) {
            const re = /data-a="ord"\s+data-i="(\d+)"/g;
            let m;
            while ((m = re.exec(html)) !== null) clickAction(env, { a: "ord", i: m[1] });
          }
          clickAction(env, { a: "quiz-check" });
          clickAction(env, { a: "quiz-next" });
        } else {
          clickAction(env, { a: "quiz-skip" });
        }
        await flushMicrotasks(6);
      }
      throw new Error("quiz did not finish");
    };

    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(15);
    clickAction(env4, { a: "auth-tab", tab: "register" });
    await flushMicrotasks(6);
    env4.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: {
            phone: { value: "+7 (914) 210-00-01" },
            invite: { value: "" },
            migrate: { checked: false }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(15);
    assert(env4.elements.get("modal-root").innerHTML.includes("is-contact-verify-sheet"), "expected mandatory OTP step after phone submit");
    env4.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "contact-verify-check" },
          elements: { d0: { value: "4" }, d1: { value: "8" }, d2: { value: "2" }, d3: { value: "9" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(25);
    if (env4.elements.get("modal-root").innerHTML.includes("Выберите рабочий режим")) {
      clickAction(env4, { a: "ws-mode-pick", mode: "student" });
      await flushMicrotasks(6);
    }
    const homeFreshHtml = env4.elements.get("main").innerHTML;
    assert(!homeFreshHtml.includes("Давай настроим подготовку"), "expected onboarding form NOT to block Главная");
    assert(homeFreshHtml.includes("tc-tg-rail") && homeFreshHtml.includes('id="tc-tg-shell"') && homeFreshHtml.includes('id="comm-chat-workspace"'), "expected fresh backend student to land on Общение (Чаты)");
    assert(env4.elements.get("side-foot").innerHTML.includes(">+1<") && env4.elements.get("top-profile").innerHTML.includes(">+1<"), "expected +1 badge on #side-profile-btn and #top-profile when prep setup is pending");

    clickAction(env4, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    const profSetupCollapsed = env4.elements.get("main").innerHTML;
    assert(profSetupCollapsed.includes('id="profile-setup-notif"') && profSetupCollapsed.includes("+1") && profSetupCollapsed.includes("Давай настроим подготовку") && !profSetupCollapsed.includes('data-f="onboard"'), "expected collapsed +1 prep setup notification inside Профиль");
    clickAction(env4, { a: "prep-setup-toggle" });
    await flushMicrotasks(2);
    const obHtml = env4.elements.get("main").innerHTML;
    const obBlock = obHtml.slice(obHtml.indexOf('id="profile-setup-notif"'), obHtml.indexOf('id="stu-linked-accounts"'));
    assert(obBlock.includes('data-f="onboard"') && obBlock.includes("Давай настроим подготовку"), "expected expanding +1 notification to show onboarding form in Профиль");
    assert(obBlock.includes("ob-subj-toggle") && obBlock.includes("Выбери предметы для подготовки"), "expected onboarding form to include subject picker chips");
    assert(!obBlock.includes("Как к тебе обращаться") && !obBlock.includes('id="ob-name"'), "should not ask display name again during onboarding");

    env4.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "onboard" } }) }, preventDefault() {} });
    await flushMicrotasks(12);
    assert(!env4.elements.get("side-foot").innerHTML.includes(">+1<") && !env4.elements.get("top-profile").innerHTML.includes(">+1<"), "expected +1 badge to clear from #side-profile-btn and #top-profile once prep setup is submitted");
    clickAction(env4, { a: "go", v: "home" });
    await flushMicrotasks(4);
    assert(env4.elements.get("side-foot").innerHTML.includes("+7 (914) 210-00-01") && env4.elements.get("main").innerHTML.includes("tc-tg-rail"), "expected phone display name in sidebar after onboarding");

    clickAction(env4, { a: "go", v: "plan" });
    await flushMicrotasks(8);
    const planBefore = env4.elements.get("main").innerHTML;
    assert(planBefore.includes('data-a="plan-act" data-id="diag-rus"') && planBefore.includes("Пройти"), "expected interactive diagnostic button in plan");
    assert(planBefore.includes('data-a="plan-act" data-id="rus-start"'), "expected interactive prep start button in plan");
    assert(planBefore.includes("https://www.gosuslugi.ru/") && planBefore.includes("Перейти на Госуслуги"), "expected Gosuslugi button");
    assert(planBefore.includes("https://www.gosuslugi.ru/vuzonline") && planBefore.includes("Изучить"), "expected uni-rules study CTA button");

    // Проходим диагностику по русскому -> автогалочка + результат
    clickAction(env4, { a: "plan-act", id: "diag-rus" });
    await flushMicrotasks(8);
    assert(env4.elements.get("main").innerHTML.includes("quiz-strip"), "expected segmented quiz progress strip");
    const diagSummary = await completeActiveQuiz(env4);
    assert(diagSummary.includes("Вернуться к плану"), "expected return-to-plan button after plan quiz");
    assert(planServerDocs.plan && planServerDocs.plan.done && planServerDocs.plan.done["diag-rus"], "expected auto checkmark for diag-rus");
    assert(planServerDocs.plan.results && planServerDocs.plan.results["diag-rus"] && planServerDocs.plan.results["diag-rus"].q === 20, "expected saved diagnostic result");

    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(8);
    const planAfterDiag = env4.elements.get("main").innerHTML;
    assert(planAfterDiag.includes("Результат:") && planAfterDiag.includes("из 20") && planAfterDiag.includes("Пройти ещё раз"), "expected rendered score and retake button in plan");

    // Фильтр в плане: Выполнено / Осталось / Все
    clickAction(env4, { a: "plan-filter", filter: "done" });
    await flushMicrotasks(6);
    const planDoneOnly = env4.elements.get("main").innerHTML;
    assert(planDoneOnly.includes("diag-rus") && !planDoneOnly.includes('data-id="uni-rules"'), "expected done filter to show only completed plan items");
    clickAction(env4, { a: "plan-filter", filter: "all" });
    await flushMicrotasks(6);

    // Проходим стартовый шаг регулярной подготовки по русскому языку -> автогалочка
    clickAction(env4, { a: "plan-act", id: "rus-start" });
    await flushMicrotasks(8);
    await completeActiveQuiz(env4);
    assert(planServerDocs.plan.done && planServerDocs.plan.done["rus-start"], "expected auto checkmark for rus-start");
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(8);
    const planAfterPrep = env4.elements.get("main").innerHTML;
    assert(planAfterPrep.includes("Продолжить") && planAfterPrep.includes("Освоено:"), "expected prep progress and continue button in plan");

    // Поиск тем на странице предмета + переключение темы оформления
    clickAction(env4, { a: "go", v: "subject", sid: "rus" });
    await flushMicrotasks(6);
    env4.emitDoc("input", { target: { id: "subj-q", value: "ударени", dataset: {} } });
    await flushMicrotasks(6);
    const subjFiltered = env4.elements.get("main").innerHTML;
    assert(subjFiltered.includes("показано") && subjFiltered.includes("subj-clear"), "expected filtered subject topics count and clear button");
    clickAction(env4, { a: "subj-clear" });
    await flushMicrotasks(6);

    const env4Toast = env4.elements.get("toast");
    env4Toast.hidden = true;
    env4Toast.textContent = "";
    env4Toast.innerHTML = "";
    const prevTopNotifHidden = env4.elements.get("top-notifs-cnt").hidden;
    const prevTopNotifText = env4.elements.get("top-notifs-cnt").textContent;
    const prevSideNotifHidden = env4.elements.get("side-notifs-cnt").hidden;
    const prevSideNotifText = env4.elements.get("side-notifs-cnt").textContent;
    clickAction(env4, { a: "theme-toggle" });
    await flushMicrotasks(6);
    assert(globalThis.document.documentElement.dataset.theme === "light", "expected first theme toggle from dark default to activate light theme");
    assert(env4.lsMap["vektor-ege:theme"] === "light", "expected persisted light theme preference");
    assert(
      env4Toast.hidden === true &&
      !env4Toast.textContent &&
      !env4Toast.innerHTML &&
      env4.elements.get("top-notifs-cnt").hidden === prevTopNotifHidden &&
      env4.elements.get("top-notifs-cnt").textContent === prevTopNotifText &&
      env4.elements.get("side-notifs-cnt").hidden === prevSideNotifHidden &&
      env4.elements.get("side-notifs-cnt").textContent === prevSideNotifText,
      "expected toggling to light theme to emit zero toasts or bell notifications"
    );
    clickAction(env4, { a: "theme-toggle" });
    await flushMicrotasks(6);
    assert(globalThis.document.documentElement.dataset.theme === "dark", "expected second toggle to activate dark theme");
    assert(
      env4Toast.hidden === true &&
      !env4Toast.textContent &&
      !env4Toast.innerHTML &&
      env4.elements.get("top-notifs-cnt").hidden === prevTopNotifHidden &&
      env4.elements.get("top-notifs-cnt").textContent === prevTopNotifText &&
      env4.elements.get("side-notifs-cnt").hidden === prevSideNotifHidden &&
      env4.elements.get("side-notifs-cnt").textContent === prevSideNotifText,
      "expected toggling back to dark theme to emit zero toasts or bell notifications"
    );
    assert(
      !/<button[^>]*data-a="theme-toggle"[^>]*\btitle=/.test(readFileText("frontend/index.html")) &&
      !readFileText("frontend/app.js").includes('topTheme.setAttribute("title"'),
      "expected theme toggle buttons not to show browser title tooltip popups"
    );
    clickAction(env4, { a: "theme-set", theme: "auto" });
    await flushMicrotasks(6);
    assert(!globalThis.document.documentElement.dataset.theme, "expected auto theme to clear data-theme");

    // Нижняя шестерёнка + «Выйти» в сайдбаре, кликабельный профиль внизу слева и кружок в мобильном топбаре, баланс снизу слева (десктоп) и сверху справа (мобилка), 4 вкладки (Учёба, Общение, Поиск, Календарь)
    const sideNavHtml = env4.elements.get("side-nav").innerHTML;
    const sideFootHtml = env4.elements.get("side-foot").innerHTML;
    const topBalHtml = env4.elements.get("top-balance-slot").innerHTML;
    const topProfHtml = env4.elements.get("top-profile").innerHTML;
    const tabHtml = env4.elements.get("tabbar").innerHTML;
    assert(!sideNavHtml.includes('data-v="profile"') && !sideNavHtml.includes("Профиль"), "expected Профиль removed from student desktop #side-nav");
    assert(
      sideFootHtml.includes("side-user-dock") &&
      sideFootHtml.includes('id="side-profile-btn"') &&
      sideFootHtml.includes('data-v="profile"') &&
      sideFootHtml.includes('data-a="theme-toggle"') &&
      sideFootHtml.includes('data-a="bug-site"') &&
      sideFootHtml.includes('id="side-notifs"') &&
      !sideFootHtml.includes('data-a="auth-logout"') &&
      !sideFootHtml.includes("Выйти"),
      "expected Discord-style floating .side-user-dock with profile, notifications, theme toggle, bug & gear buttons, and no Logout button in sidebar footer"
    );
    assert(topProfHtml.includes("avatar") && env4.elements.get("top-profile").dataset.v === "profile", "expected #top-profile avatar circle pointing to student profile");
    assert(!sideFootHtml.includes("Админ-панель") && !sideFootHtml.includes("Система и API"), "expected Admin panel and System/API links hidden from student sidebar footer");
    assert(
      !sideFootHtml.includes("side-site-links") && !sideFootHtml.includes("side-role-seg"),
      "expected Ученик / Преподаватель role switcher buttons removed from sidebar footer"
    );
    assert(sideFootHtml.includes('id="side-balance-slot"') && sideFootHtml.includes("top-bal-pill") && sideFootHtml.includes("Пополнить"), "expected persistent student bottom-left balance slot inside #side-foot");
    assert(topBalHtml.includes("top-bal-pill") && topBalHtml.includes("Пополнить") && !env4.elements.get("top-balance-slot").hidden, "expected persistent student top-right balance slot in mobile .topbar");
    assert(!env4.elements.get("main").innerHTML.includes("desktop-top-bar"), "expected duplicate desktop-top-bar removed");
    assert(!sideNavHtml.includes('data-v="teacher-agent"') && !sideNavHtml.includes(">ИИ<"), "expected ИИ omitted from student desktop #side-nav (chats live in #side-ta-slot)");
    for (const label of ["Календарь", "Общение", "Ещё"]) {
      assert(sideNavHtml.includes(label), `expected ${label} in unified desktop sidebar`);
    }
    assert(
      env4.elements.get("side-ta-slot").hidden === false &&
      env4.elements.get("side-ta-slot").innerHTML.includes('id="ta-new-chat-btn"') &&
      env4.elements.get("side-ta-slot").innerHTML.includes("Новый чат"),
      "expected #side-ta-slot to render + Новый чат below nav divider for desktop student"
    );
    clickAction(env4, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    const expandedStuSideHtml = env4.elements.get("side-nav").innerHTML;
    assert(
      expandedStuSideHtml.includes('id="side-nav-more-list"') &&
      expandedStuSideHtml.includes("Поиск") &&
      expandedStuSideHtml.includes("Курсы") &&
      expandedStuSideHtml.includes("Свернуть"),
      "expected clicking side-nav-more-toggle to expand Поиск and Курсы inside #side-nav"
    );
    clickAction(env4, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    for (const label of ["Общение", "ИИ", "Поиск", "Курсы", "Календарь"]) {
      assert(tabHtml.includes(label), `expected ${label} in bottom tabbar`);
    }
    assert(!sideNavHtml.includes("Учёба") && !sideNavHtml.includes('data-v="tests"') && !tabHtml.includes("Учёба") && !tabHtml.includes('data-v="tests"'), "expected Учёба removed from sidebar and mobile tabbar");
    assert(!tabHtml.includes('data-a="learn-back"') && !sideNavHtml.includes("side-learn-sub"), "expected contextual Study sub-nav and learn-back removed");
    assert(!tabHtml.includes("Справочник") && !sideNavHtml.includes("Справочник"), "expected Справочник removed from Study navigation");
    clickAction(env4, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    const profTabHtml = env4.elements.get("tabbar").innerHTML;
    assert(!profTabHtml.includes("Профиль") && !profTabHtml.includes('data-v="profile"'), "expected Профиль removed from mobile #tabbar");
    assert(!profTabHtml.includes("Учёба") && !profTabHtml.includes('data-v="tests"'), "expected Учёба omitted from bottom tabbar on profile");
    for (const label of ["Общение", "ИИ", "Поиск", "Курсы", "Календарь"]) {
      assert(profTabHtml.includes(label), `expected ${label} restored in bottom tabbar outside Study`);
    }
    const stuProfileHtml = env4.elements.get("main").innerHTML;
    assert(!stuProfileHtml.includes("Как администратор") && !stuProfileHtml.includes("Система и API"), "expected student settings to hide administrator role button");

    // Раздел «Учёба»: до записи показывается только форма «Ищу преподавателя» и пустое состояние без чужих преподавателей
    clickAction(env4, { a: "go", v: "study" });
    await flushMicrotasks(6);
    const studyEmptyHtml = env4.elements.get("main").innerHTML;
    assert(
      studyEmptyHtml.includes("Вы пока не записаны ни к одному преподавателю") &&
      studyEmptyHtml.includes('data-a="phone-country-toggle" data-scope="lead-wa"') &&
      studyEmptyHtml.includes('id="lead-wa"') &&
      studyEmptyHtml.includes('value="+7 "') &&
      !studyEmptyHtml.includes("https://wa.me/"),
      "expected study view to list ONLY enrolled tutors, include region picker + auto '+7 ' on lead-wa, and omit unbooked tutors"
    );
    assert(studyEmptyHtml.includes("Ищу преподавателя по предметам") && studyEmptyHtml.includes("lead-subjects"), "expected student lead form with multi-select subjects inside study view");

    // Публикация студентом запроса «Ищу преподавателя» с мультивыбором Химия + Биология
    clickAction(env4, { a: "lead-subj-pick", v: "bio" });
    await flushMicrotasks(2);
    env4.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "student-lead" }, elements: { targetPrice: { value: "1150" }, whatsapp: { value: "79142100999" }, comment: { value: "Нужна химия и биология ЕГЭ на 85+" } } }) }, preventDefault() {} });
    await flushMicrotasks(3);
    const afterLeadHtml = env4.elements.get("main").innerHTML;
    assert(afterLeadHtml.includes("Опубликовано для преподавателей") && afterLeadHtml.includes('id="student-leads-table"') && afterLeadHtml.includes("bb-data-table") && afterLeadHtml.includes("data-label=") && afterLeadHtml.includes("Химия") && afterLeadHtml.includes("Биология"), "expected submitted multi-subject student lead to render in Brandbook #student-leads-table");

    // Модель гарантии возврата 1-го урока (активная кнопка на Анне Соколовой, серая на Илье Николаеве), условная галочка verified и СБП-пополнение от 490 ₽
    clickAction(env4, { a: "go", v: "market" });
    await flushMicrotasks(4);
    const marketViewHtml = env4.elements.get("main").innerHTML;
    const nikCard = marketViewHtml.split("</article>").find((c) => c.includes("Илья Николаев")) || "";
    assert(
      marketViewHtml.includes('class="btn soft sm trial-guar-btn is-active"') &&
      marketViewHtml.includes("Возврат за 1-й урок") &&
      marketViewHtml.includes('class="btn ghost sm trial-guar-btn is-grey"') &&
      marketViewHtml.includes("Без бесплатного 1-го") &&
      marketViewHtml.includes("verified-badge") &&
      nikCard.includes("Илья Николаев") &&
      !nikCard.includes("verified-badge"),
      "expected per-tutor 1st-lesson guarantee status (green vs grey) and conditional verified checkmark (absent on unverified Илья Николаев)"
    );
    clickAction(env4, { a: "book-open", id: "tut-nikolaev" });
    await flushMicrotasks(2);
    const nikModalHtml = env4.elements.get("modal-root").innerHTML;
    assert(
      nikModalHtml.includes('class="trial-guar-box is-grey"') &&
      nikModalHtml.includes("Преподаватель не хочет проводить первый урок бесплатно") &&
      nikModalHtml.includes("tutor-modal-head") &&
      !nikModalHtml.includes('data-a="book-mode"'),
      "expected non-guarantee tutor modal to display grey explanation box without horizontal mode tabs"
    );
    clickAction(env4, { a: "book-close" });
    await flushMicrotasks(2);
    clickAction(env4, { a: "bal-open" });
    await flushMicrotasks(2);
    const balModalHtml = env4.elements.get("modal-root").innerHTML;
    assert(
      balModalHtml.includes("Баланс и пополнение") &&
      balModalHtml.includes("первый платёж от 490 ₽") &&
      balModalHtml.includes("ygo-pay-rail") &&
      balModalHtml.includes("<b>СБП</b>") &&
      !balModalHtml.includes("СБП · Банк") &&
      balModalHtml.includes('viewBox="0 0 266 325"') &&
      balModalHtml.includes("#4286C5") &&
      balModalHtml.includes("#C72C54") &&
      balModalHtml.includes('data-a="bal-method" data-v="sbp"') &&
      balModalHtml.includes('data-a="bal-card-open"') &&
      balModalHtml.includes("+3%") &&
      balModalHtml.indexOf("ygo-pay-rail") < balModalHtml.indexOf('id="bal-custom-amount"') &&
      balModalHtml.includes("bal-flat-sec") &&
      !balModalHtml.includes("bal-plan-grid") &&
      !balModalHtml.includes("wallet-bar") &&
      !balModalHtml.includes("hh-notice-card") &&
      !balModalHtml.includes("notice warn"),
      "expected Yandex Go horizontal L->R payment rail above amount input without tariffs or rounded wrapper boxes"
    );
    const detectMetaFn = globalThis.EGE && globalThis.EGE.ui && globalThis.EGE.ui.detectCardMeta;
    assert(typeof detectMetaFn === "function", "expected EGE.ui.detectCardMeta helper to be exported");
    assert(
      detectMetaFn("2202 2012 3456 9012").brand === "МИР" && detectMetaFn("2202 2012 3456 9012").bankName === "СберБанк" &&
      detectMetaFn("2200 2412 3456 9012").brand === "МИР" && detectMetaFn("2200 2412 3456 9012").bankName === "ВТБ" &&
      detectMetaFn("2202 2412 3456 9012").brand === "МИР" && detectMetaFn("2202 2412 3456 9012").bankName === "ВТБ" &&
      detectMetaFn("2200 7012 3456 9012").brand === "МИР" && detectMetaFn("2200 7012 3456 9012").bankName === "Т-Банк" &&
      detectMetaFn("2200 1512 3456 9012").brand === "МИР" && detectMetaFn("2200 1512 3456 9012").bankName === "Альфа-Банк" &&
      detectMetaFn("2204 2412 3456 9012").brand === "МИР" && detectMetaFn("2204 2412 3456 9012").bankName === "Ozon Банк" &&
      detectMetaFn("2204 3112 3456 9012").brand === "МИР" && detectMetaFn("2204 3112 3456 9012").bankName === "Яндекс Банк" &&
      detectMetaFn("2203 4112 3456 9012").brand === "МИР" && detectMetaFn("2203 4112 3456 9012").bankName === "Райффайзенбанк" &&
      detectMetaFn("4276 0000 0000 1234").brand === "VISA" && detectMetaFn("4276 0000 0000 1234").bankName === "СберБанк" &&
      detectMetaFn("5536 9100 0000 1234").brand === "Mastercard" && detectMetaFn("5536 9100 0000 1234").bankName === "Т-Банк" &&
      detectMetaFn("4154 0000 0000 1234").brand === "VISA" && detectMetaFn("4154 0000 0000 1234").bankName === "Альфа-Банк" &&
      detectMetaFn("2221 0000 0000 1234").brand === "Mastercard" &&
      detectMetaFn("6200 0000 0000 1234").brand === "UnionPay",
      "expected accurate Russian BIN payment network and issuing bank detection"
    );
    env4.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bal-custom" }, elements: { amount: { value: "300" } } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    assert(env4.elements.get("modal-root").innerHTML.includes("Первое пополнение на занятия — минимум 490 ₽"), "expected first top-up below 490 ₽ to be rejected");
    clickAction(env4, { a: "bal-card-open" });
    await flushMicrotasks(2);
    const balCardHtml = env4.elements.get("modal-root").innerHTML;
    assert(
      balCardHtml.includes("is-card-bind-sheet") &&
      balCardHtml.includes("ygo-bank-card") &&
      balCardHtml.includes("ygo-mir-svg") &&
      balCardHtml.includes("МИР") &&
      balCardHtml.includes('id="bal-card-num"') &&
      balCardHtml.includes('id="bal-card-exp"') &&
      balCardHtml.includes('id="bal-card-cvc"') &&
      balCardHtml.includes("Привязать карту"),
      "expected Yandex Go dark virtual card binding sheet with official MIR logo SVG when clicking Add Card"
    );
    env4.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bal-card-bind" }, elements: { cardNum: { value: "2202" } } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    assert(env4.elements.get("modal-root").innerHTML.includes("Укажите 16 цифр карты"), "expected incomplete card fields to be rejected in Yandex Go bind sheet");
    env4.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "bal-card-bind" },
          elements: {
            cardNum: { value: "2202 2012 3456 9012" },
            cardExp: { value: "12/28" },
            cardCvc: { value: "789" }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(3);
    const afterBindHtml = env4.elements.get("modal-root").innerHTML;
    assert(
      afterBindHtml.includes("is-balance-sheet") &&
      afterBindHtml.includes("ygo-mir-svg") &&
      afterBindHtml.includes("МИР") &&
      afterBindHtml.includes("СберБанк") &&
      afterBindHtml.includes("•• 9012") &&
      afterBindHtml.includes("Комиссия карты 3%"),
      "expected bound MIR Sberbank card •• 9012 with MIR SVG logo to appear selected in horizontal rail with +3% fee calculation"
    );
    clickAction(env4, { a: "bal-method", v: "sbp" });
    await flushMicrotasks(2);
    env4.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bal-custom" }, elements: { amount: { value: "6500" } } }) }, preventDefault() {} });
    await flushMicrotasks(4);
    if (env4.elements.get("modal-root").innerHTML.includes('data-a="bal-qr-sim"')) {
      clickAction(env4, { a: "bal-qr-sim" });
      await flushMicrotasks(5);
    }
    assert(hasNum(env4.elements.get("side-foot").innerHTML, "6 500") && hasNum(env4.elements.get("top-balance-slot").innerHTML, "6 500"), "expected custom top-up to reach 6500 ₽ and sync both bottom-left & top-right student balance");
    if (env4.elements.get("modal-root").innerHTML.trim()) clickAction(env4, { a: "bal-close" });
    clickAction(env4, { a: "trial-open", id: "tut-sokolova" });
    await flushMicrotasks(2);
    const sokModalHtml = env4.elements.get("modal-root").innerHTML;
    assert(sokModalHtml.includes('class="trial-guar-box is-active"') && sokModalHtml.includes('value="1200"'), "expected active 1st-lesson guarantee modal for tut-sokolova at hourly rate 1200 ₽");
    clickAction(env4, { a: "book-submit" });
    await flushMicrotasks(3);
    assert(hasNum(env4.elements.get("side-foot").innerHTML, "5 300") && hasNum(env4.elements.get("top-balance-slot").innerHTML, "5 300"), "expected 1 200 ₽ escrow reservation to reduce available balance from 6500 to 5300");
    assert(env4.elements.get("main").innerHTML.includes('id="home-bids-section"'), "expected book-submit to navigate student straight to Главная (#home-bids-section)");
    clickAction(env4, { a: "go", v: "market" });
    await flushMicrotasks(2);
    const env4MarketHtml = env4.elements.get("main").innerHTML;
    assert(
      !env4MarketHtml.includes('id="student-bookings-table"') &&
      !env4MarketHtml.includes("Мои заявки") &&
      !env4MarketHtml.includes("Отправленные отклики и ставки"),
      "expected duplicate #student-bookings-table (Мои заявки) to be removed from /market"
    );
    const landingMarketHtml = globalThis.EGE.views.marketplace.marketSectionHTML({ landing: true });
    assert(
      !landingMarketHtml.includes('id="student-bookings-table"') &&
      !landingMarketHtml.includes("Отправленные отклики и ставки") &&
      !landingMarketHtml.includes("mkt-foot-bal"),
      "expected landing marketSectionHTML not to leak student bookings table or balance bar"
    );
    clickAction(env4, { a: "bal-open" });
    await flushMicrotasks(2);
    assert(env4.elements.get("modal-root").innerHTML.includes("от 100 ₽"), "expected subsequent top-ups from 100 ₽ once initial 490 ₽ is paid");
    clickAction(env4, { a: "bal-method", v: "card" });
    await flushMicrotasks(2);
    env4.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "bal-custom" },
          elements: { amount: { value: "100" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(5);
    assert(
      hasNum(env4.elements.get("side-foot").innerHTML, "5 400") &&
      hasNum(env4.elements.get("top-balance-slot").innerHTML, "5 400"),
      "expected subsequent 100 ₽ bound-card top-up to credit 100 ₽ cleanly to reach 5400 ₽"
    );

    clickAction(env4, { a: "go", v: "study" });
    await flushMicrotasks(4);
    const studyBookedHtml = env4.elements.get("main").innerHTML;
    assert(
      studyBookedHtml.includes('id="study-week-strip"') &&
      !studyBookedHtml.includes('id="student-bookings-table"') &&
      !studyBookedHtml.includes("Мои заявки") &&
      !studyBookedHtml.includes("Календарь ваших уроков") &&
      !studyBookedHtml.includes('id="study-schedule-table"') &&
      !studyBookedHtml.includes("Запланированные уроки") &&
      studyBookedHtml.includes('id="study-billing-notice"') &&
      studyBookedHtml.includes("Баланса хватает на все уроки") &&
      studyBookedHtml.includes("https://wa.me/") &&
      studyBookedHtml.includes("Соколова"),
      "expected study view without #study-schedule-table, showing top billing notice and WhatsApp link for Соколова"
    );
    clickAction(env4, { a: "study-billing-toggle" });
    await flushMicrotasks(2);
    const studyDetailsHtml = env4.elements.get("main").innerHTML;
    assert(
      studyDetailsHtml.includes('id="study-billing-details"') &&
      studyDetailsHtml.includes("Почему такая сумма:") &&
      studyDetailsHtml.includes("Соколова"),
      "expected Подробнее button in study billing notice to expand lesson-by-lesson explanation"
    );
    clickAction(env4, { a: "study-billing-toggle" });
    await flushMicrotasks(2);
    assert(
      !env4.elements.get("main").innerHTML.includes('id="study-billing-details"'),
      "expected second click on study-billing-toggle to collapse explanation"
    );
    clickAction(env4, { a: "study-tab", tab: "chats" });
    await flushMicrotasks(4);
    assert(env4.elements.get("main").innerHTML.includes("hh-chat-list") && env4.elements.get("main").innerHTML.includes('id="study-chats-table"') && env4.elements.get("main").innerHTML.includes("bb-data-table") && env4.elements.get("main").innerHTML.includes("https://wa.me/"), "expected WhatsApp chat list in Brandbook #study-chats-table only for booked tutor in study chats tab");
    clickAction(env4, { a: "study-chats-cols", cols: "3" });
    await flushMicrotasks(3);
    assert(env4.elements.get("main").innerHTML.includes("bb-data-table cols-3"), "expected study-chats-cols=3 to re-render #study-chats-table with 3 columns");
    env4.emitDoc("input", { target: { id: "study-chats-q", value: "НетПреподавателя", dataset: { a: "study-chats-q" } } });
    await flushMicrotasks(3);
    assert(env4.elements.get("main").innerHTML.includes('data-label="Результат"'), "expected study-chats-q input to filter and re-render #study-chats-table");
    clickAction(env4, { a: "study-chats-filter", v: "all", clearQ: "1" });
    clickAction(env4, { a: "study-chats-cols", cols: "5" });
    await flushMicrotasks(2);

    // Устаревший роут tutor редиректит в «Курсы» без «Учёбы» и «Справочника»
    clickAction(env4, { a: "go", v: "tutor" });
    await flushMicrotasks(6);
    const guideHome = env4.elements.get("main").innerHTML;
    const guideTabHtml = env4.elements.get("tabbar").innerHTML;
    const guideSideHtml = env4.elements.get("side-nav").innerHTML;
    assert(
      !guideTabHtml.includes("Учёба") &&
      !guideTabHtml.includes("Справочник") &&
      !guideTabHtml.includes('data-tab="guide"') &&
      !guideTabHtml.includes("Вернуться") &&
      guideTabHtml.includes('data-a="go" data-v="tutor-courses"') &&
      !guideSideHtml.includes("Учёба") &&
      !guideSideHtml.includes("Справочник") &&
      !guideSideHtml.includes('data-tab="guide"') &&
      !guideSideHtml.includes("side-learn-sub") &&
      !guideHome.includes('id="guide-q"') &&
      !guideHome.includes("Справочник") &&
      !guideHome.includes("learn-subj-bar") &&
      guideHome.includes('id="ta-course-builder"'),
      "expected legacy tutor route to redirect to Курсы (#ta-course-builder) without Учёба, Справочник or guide search"
    );

    // Автоматические «Показатели» + ненулевое время завершённых тестов + свернутый ручной ввод
    clickAction(env4, { a: "go", v: "stats" });
    await flushMicrotasks(8);
    const statsHtml = env4.elements.get("main").innerHTML;
    assert(statsHtml.includes("По предметам (автоматически)") && statsHtml.includes("Освоено вопросов"), "expected automatic per-subject analytics cards");
    assert(statsHtml.includes('<details class="card manual-box">'), "expected manual forms collapsed inside details.manual-box");
    assert(!statsHtml.includes('<span class="tile-label">Сегодня</span><span class="tile-value">0 мин</span>'), "expected non-zero auto time after completed quizzes");

    // Завершённый вариант с известной шкалой (биология) автоматически сохраняется в «Показатели»
    clickAction(env4, { a: "quiz-variant", sid: "bio" });
    await flushMicrotasks(8);
    for (let guard = 0; guard < 45; guard++) {
      const qHtml = env4.elements.get("main").innerHTML;
      if (qHtml.includes("Итоги ·")) break;
      if (guard === 0) {
        if (qHtml.includes('id="ans"')) env4.emitDoc("input", { target: { id: "ans", value: "тест", dataset: {} } });
        else if (qHtml.includes('id="self-text"')) env4.emitDoc("input", { target: { id: "self-text", value: "ответ", dataset: {} } });
        else if (qHtml.includes('data-a="pick"')) {
          const m = /data-a="pick"\s+data-i="(\d+)"/.exec(qHtml);
          if (m) clickAction(env4, { a: "pick", i: m[1] });
        } else if (qHtml.includes('data-a="match"')) {
          const re = /data-a="match"\s+data-l="(\d+)"\s+data-r="0"/g;
          let m;
          while ((m = re.exec(qHtml)) !== null) clickAction(env4, { a: "match", l: m[1], r: "0" });
        } else if (qHtml.includes('data-a="ord"')) {
          const re = /data-a="ord"\s+data-i="(\d+)"/g;
          let m;
          while ((m = re.exec(qHtml)) !== null) clickAction(env4, { a: "ord", i: m[1] });
        }
        clickAction(env4, { a: "quiz-check" });
        clickAction(env4, { a: "quiz-next" });
      } else {
        clickAction(env4, { a: "quiz-skip" });
      }
      await flushMicrotasks(6);
    }
    const varSummary = env4.elements.get("main").innerHTML;
    assert(varSummary.includes("Итоги ·") && varSummary.includes("Сохранено в «Показателях»"), "expected variant summary to auto-save to mocks");
    assert(planServerDocs.mocks && planServerDocs.mocks.m && Object.keys(planServerDocs.mocks.m).length >= 1, "expected auto-saved mock record in server docs");
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(6);

    // Подсказка без спойлера + пауза теста при переходе в конспект темы и другие разделы + сохранение активного теста
    clickAction(env4, { a: "quiz-mixed", sid: "bio" });
    await flushMicrotasks(8);
    const quizStartHtml = env4.elements.get("main").innerHTML;
    assert(quizStartHtml.includes('data-a="quiz-hint"') && !quizStartHtml.includes('data-a="quiz-guide"') && !quizStartHtml.includes("Справочник"), "expected quiz hint button without Справочник");
    clickAction(env4, { a: "quiz-hint" });
    await flushMicrotasks(6);
    const quizHintedHtml = env4.elements.get("main").innerHTML;
    assert(quizHintedHtml.includes("Где искать информацию в конспекте") && quizHintedHtml.includes("Открыть конспект темы") && !quizHintedHtml.includes('data-a="quiz-guide"') && !quizHintedHtml.includes("Справочник"), "expected spoiler-safe topic note hint box without Справочник");
    clickAction(env4, { a: "quiz-hint" });
    clickAction(env4, { a: "quiz-hint" });
    await flushMicrotasks(4);

    const openTopicMatch = /data-a="open-topic"[^>]*data-id="([^"]+)"/.exec(quizHintedHtml);
    if (openTopicMatch) clickAction(env4, { a: "open-topic", id: openTopicMatch[1] });
    else clickAction(env4, { a: "go", v: "tests" });
    await flushMicrotasks(8);
    const pausedInTopic = env4.elements.get("main").innerHTML;
    assert(pausedInTopic.includes("quiz-resume") && pausedInTopic.includes("Вернуться к тесту") && !env4.elements.get("tabbar").innerHTML.includes("Справочник"), "expected paused quiz banner in topic view without Справочник");
    assert(!!env4.lsMap["vektor-ege:active-quiz"], "expected unfinished quiz snapshot persisted in localStorage");

    clickAction(env4, { a: "go", v: "stats" });
    await flushMicrotasks(6);
    assert(env4.elements.get("main").innerHTML.includes("quiz-resume"), "expected paused quiz banner in stats view too");

    clickAction(env4, { a: "go", v: "quiz" });
    await flushMicrotasks(6);
    assert(env4.elements.get("main").innerHTML.includes("Где искать информацию в конспекте"), "expected quiz state and hint box preserved after returning");

    const hintedSummary = await completeActiveQuiz(env4);
    assert(hintedSummary.includes("подсказ"), "expected hint count displayed in quiz summary");
    assert(!env4.lsMap["vektor-ege:active-quiz"], "expected active quiz snapshot cleared upon completion");
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(6);

    // Показатели: среднее число подсказок за тест + повторяемость вопросов (1 раз / 2 раза)
    clickAction(env4, { a: "go", v: "stats" });
    await flushMicrotasks(8);
    const statsBeforeRepeat = env4.elements.get("main").innerHTML;
    assert(statsBeforeRepeat.includes("Подсказок за тест") && statsBeforeRepeat.includes("Повторяемость вопросов"), "expected average hints and question repeatability section in stats");
    const firstQMatch = /data-a="quiz-one"\s+data-id="([^"]+)"/.exec(statsBeforeRepeat);
    assert(firstQMatch, "expected at least one solved question listed in repeatability card");
    const repeatQid = firstQMatch[1];

    clickAction(env4, { a: "quiz-one", id: repeatQid, back: "stats" });
    await flushMicrotasks(6);
    await completeActiveQuiz(env4);
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(8);

    clickAction(env4, { a: "stats-rep", k: "2" });
    await flushMicrotasks(6);
    const statsRep2 = env4.elements.get("main").innerHTML;
    assert(statsRep2.includes(`data-id="${repeatQid}"`), "expected re-solved question to move into 2-times bucket");
    assert(statsRep2.includes("ответов 2"), "expected updated attempt count of 2 for re-solved question");

    // 5. Убран статус «Сохранено на сервере», кнопка бага на сайте и на заданиях + шаблон №11 и формат ЕГЭ (Русский №11, Биология №2)
    const cleanSideFoot = env4.elements.get("side-foot").innerHTML;
    assert(!cleanSideFoot.includes("Сохранено на сервере"), "expected normal server-saved sync status to stay hidden");
    assert(cleanSideFoot.includes('data-a="bug-site"'), "expected site bug button in sidebar footer");
    const syncSpan = env4.elements.get("side-foot").querySelector("span");
    assert(syncSpan && syncSpan.textContent === "", "expected empty sync text in normal synced state");

    clickAction(env4, { a: "bug-site" });
    await flushMicrotasks(4);
    const siteBugModal = env4.elements.get("modal-root").innerHTML;
    assert(siteBugModal.includes("mailto:willagegg@gmail.com"), "expected site bug modal mailto link to willagegg@gmail.com");
    assert(siteBugModal.includes("Баг на сайте"), "expected pre-filled site bug subject");
    clickAction(env4, { a: "bug-close" });
    await flushMicrotasks(4);
    assert(env4.elements.get("modal-root").innerHTML === "", "expected bug-close to dismiss modal");

    clickAction(env4, { a: "go", v: "profile" });
    await flushMicrotasks(3);
    assert(
      env4.elements.get("main").innerHTML.includes('id="stu-linked-accounts"') &&
      env4.elements.get("main").innerHTML.includes("Привязать Google") &&
      env4.elements.get("main").innerHTML.includes("Привязать Telegram"),
      "expected local student profile to offer both Привязать Google and Привязать Telegram"
    );
    clickAction(env4, { a: "pf-link-google" });
    await flushMicrotasks(2);
    assert(env4.elements.get("main").innerHTML.includes('id="pf-link-google-inp"'), "expected pf-link-google to open Google email input");
    env4.emitDoc("input", { target: { id: "pf-link-google-inp", value: "student@gmail.com", dataset: { d: "pf.linkGoogle" } } });
    clickAction(env4, { a: "pf-link-google-save" });
    await flushMicrotasks(2);
    assert(
      env4.elements.get("main").innerHTML.includes("student@gmail.com") &&
      env4.elements.get("main").innerHTML.includes("Привязан ✓"),
      "expected Google link to persist inside student profile"
    );

    clickAction(env4, { a: "quiz-variant", sid: "rus" });
    await flushMicrotasks(8);
    let rus11Html = env4.elements.get("main").innerHTML;
    for (let step = 0; step < 15 && !rus11Html.includes('data-qnum="11"'); step++) {
      clickAction(env4, { a: "quiz-skip" });
      await flushMicrotasks(4);
      rus11Html = env4.elements.get("main").innerHTML;
    }
    assert(rus11Html.includes('data-qnum="11"'), "expected to reach Russian variant question #11");
    assert(rus11Html.includes("Укажите варианты ответов"), "expected full 5-row multi EGE format for Russian question #11");
    const rus11BugMatch = /data-a="bug-q"\s+data-qid="([^"]+)"\s+data-qnum="11"/.exec(rus11Html);
    assert(rus11BugMatch, "expected bug-q button with qnum=11 on Russian question #11");

    clickAction(env4, { a: "bug-q", qid: rus11BugMatch[1], qnum: "11" });
    await flushMicrotasks(4);
    const q11BugModal = env4.elements.get("modal-root").innerHTML;
    assert(q11BugModal.includes("Баг в задании №11"), "expected pre-filled subject for question #11");
    assert(q11BugModal.includes("На задании №11 неправильно сделано"), "expected template referencing question #11");
    assert(q11BugModal.includes("mailto:willagegg@gmail.com?subject="), "expected mailto link in question #11 bug modal");

    env4.emitDoc("input", { target: { id: "bug-body", value: "На задании №11 неправильно указан ответ в ключе", dataset: {} } });
    await flushMicrotasks(2);
    const liveMailHref = env4.elements.get("bug-mailto").href || "";
    assert(liveMailHref.startsWith("mailto:willagegg@gmail.com?subject=") && liveMailHref.includes(encodeURIComponent("неправильно указан ответ в ключе")), "expected #bug-mailto href to track edits to #bug-body");
    clickAction(env4, { a: "bug-close" });
    await flushMicrotasks(2);
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(6);

    clickAction(env4, { a: "quiz-variant", sid: "bio" });
    await flushMicrotasks(8);
    let bio2Html = env4.elements.get("main").innerHTML;
    for (let step = 0; step < 5 && !bio2Html.includes('data-qnum="2"'); step++) {
      clickAction(env4, { a: "quiz-skip" });
      await flushMicrotasks(4);
      bio2Html = env4.elements.get("main").innerHTML;
    }
    assert(bio2Html.includes('data-qnum="2"'), "expected to reach Biology variant question #2");
    assert(
      (/увеличил[ао]сь/.test(bio2Html) && /уменьшил[ао]сь/.test(bio2Html) && /не изменил[ао]сь/.test(bio2Html)),
      "expected experiment match format for Biology question #2"
    );
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(6);

    // Русский вариант №22 -> 5-строчное соответствие (средства выразительности), №23 -> анализ текста
    clickAction(env4, { a: "quiz-variant", sid: "rus" });
    await flushMicrotasks(8);
    let rus22Html = env4.elements.get("main").innerHTML;
    for (let step = 0; step < 30 && !rus22Html.includes('data-qnum="22"'); step++) {
      clickAction(env4, { a: "quiz-skip" });
      await flushMicrotasks(4);
      rus22Html = env4.elements.get("main").innerHTML;
    }
    assert(rus22Html.includes('data-qnum="22"'), "expected to reach Russian variant question #22");
    assert(rus22Html.includes("data-l=\"4\""), "expected 5-row match (A-D) for Russian variant question #22");
    clickAction(env4, { a: "quiz-skip" });
    await flushMicrotasks(4);
    const rus23Html = env4.elements.get("main").innerHTML;
    assert(rus23Html.includes('data-qnum="23"'), "expected to reach Russian variant question #23 after #22");
    clickAction(env4, { a: "quiz-exit" });
    await flushMicrotasks(6);

    await flushMicrotasks(6);

    // 7. Проверка лендинга, тарифов 0/5к/10к, кружочков календаря и inDrive-заявки
    const env5Docs = {};
    const env5ChatMsgs = {};
    const env5SessionStorage = {};
    const env5Tutors = buildTestServerTutors(36);
    const env5Bookings = [];
    const env5Disputes = [];
    const env5Reviews = {};
    const env5Leads = [
      {
        id: "lead-srv-1",
        studentName: "Максим И.",
        subjects: ["bio", "chem"],
        exam: "ЕГЭ",
        format: "Онлайн",
        targetPrice: 1100,
        scheduleNote: "Пн и Ср после 16:00",
        comment: "Нужна подготовка на 85+",
        whatsapp: "+79142100777",
        responded: false,
        mine: false
      }
    ];
    const env5Intents = {};
    let env5IntentSeq = 0;
    let env5WalletRub = 0;
    let env5InitialPaid = false;
    let env5TutorWallet = { depositedRub: 0, withdrawnRub: 0, payouts: [] };
    const env5TutorCabState = buildTestTutorCabinetMarketState();
    let env5User = null;
    let env5LastPhoneSend = null;
    const env5Fetch = async (url, init) => {
      init = init || {};
      const method = init.method || "GET";
      const mkRes = (status, jsonObj) => ({ ok: status >= 200 && status < 300, status, headers: { get: () => "application/json" }, json: async () => jsonObj });
      if (url === "/api/me") {
        return mkRes(200, {
          user: env5User,
          ai: { enabled: false },
          inviteRequired: false,
          providers: { local: true, phone: true, google: false, telegram: false },
          payments: { provider: "tbank", enabled: true, tbankEnabled: true, receiptEnabled: false }
        });
      }
      if (url === "/api/auth/phone/send") {
        const b = JSON.parse(init.body);
        env5LastPhoneSend = b;
        return mkRes(200, { ok: true, phone: b.phone, channel: b.channel || "wa" });
      }
      if (url === "/api/auth/phone/verify") {
        const b = JSON.parse(init.body);
        env5User = { id: 15, username: "u_4567", displayName: b.phone || "+7 (701) 123-45-67", authProvider: b.authProvider || "google", role: b.role || "student" };
        return mkRes(200, { user: env5User });
      }
      if (url.startsWith("/api/tutors/") && url.includes("/reviews")) {
        const tid = decodeURIComponent(url.slice("/api/tutors/".length).split("/")[0]);
        if (method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const list = env5Reviews[tid] || (env5Reviews[tid] = []);
          const rev = Object.assign({ id: "rev-" + (list.length + 1), createdAt: new Date().toISOString() }, b);
          list.unshift(rev);
          const avg = list.reduce((s, r) => s + (Number(r.rating) || 5), 0) / list.length;
          return mkRes(200, { ok: true, review: rev, summary: { count: list.length, rating: Number(avg.toFixed(1)) } });
        }
        return mkRes(200, { ok: true, reviews: env5Reviews[tid] || [] });
      }
      if (url.startsWith("/api/tutors")) {
        const pubMap = new Map();
        if (env5User && env5User.role === "tutor") {
          (env5TutorCabState.profiles || []).forEach((p) => {
            if (p && p.id && p.published !== false) pubMap.set(String(p.id), p);
          });
        }
        env5Tutors.forEach((t) => {
          if (t && t.id && !pubMap.has(String(t.id))) pubMap.set(String(t.id), t);
        });
        return mkRes(200, { ok: true, tutors: Array.from(pubMap.values()) });
      }
      if (url === "/api/market/state") {
        return mkRes(200, {
          ok: true,
          authenticated: Boolean(env5User),
          wallet: { balanceRub: env5WalletRub, frozenRub: 0, initialPaid: env5InitialPaid, savedCards: [] },
          bookings: env5Bookings,
          contacts: {},
          disputes: env5Disputes,
          tutors: env5Tutors,
          leads: env5Leads,
          directions: [],
          reviewsSummary: {}
        });
      }
      if (url === "/api/payments/topup" && method === "POST") {
        const b = JSON.parse(init.body || "{}");
        const amt = Number(b.amount) || 0;
        const iid = "pi-env5-" + (++env5IntentSeq);
        const intent = { id: iid, amountRub: amt, status: "pending", method: b.method || "sbp", planId: b.planId || "trial5k" };
        env5Intents[iid] = intent;
        return mkRes(200, { ok: true, mode: "qr", sandbox: true, localMock: true, intent });
      }
      if (url === "/api/payments/tbank/sandbox/simulate" && method === "POST") {
        const b = JSON.parse(init.body || "{}");
        const intent = env5Intents[b.orderId] || { id: b.orderId, amountRub: 4590, status: "pending", planId: "trial5k" };
        intent.status = "succeeded";
        if (intent.planId === "tutor_deposit") {
          env5TutorWallet.depositedRub += Number(intent.amountRub) || 0;
          env5TutorCabState.depositedRub = env5TutorWallet.depositedRub;
          env5TutorCabState.availableRub = Number(env5TutorCabState.availableRub || 0) + (Number(intent.amountRub) || 0);
          return mkRes(200, { ok: true, intent, tutorSummary: env5TutorCabState });
        }
        env5WalletRub += Number(intent.amountRub) || 0;
        if (env5WalletRub >= 490) env5InitialPaid = true;
        return mkRes(200, { ok: true, intent, wallet: { balanceRub: env5WalletRub, initialPaid: env5InitialPaid, planId: intent.planId || "trial5k" } });
      }
      if (url.startsWith("/api/payments/intents/")) {
        const iid = decodeURIComponent(url.slice("/api/payments/intents/".length));
        const intent = env5Intents[iid] || { id: iid, amountRub: 0, status: "succeeded" };
        return mkRes(200, { ok: true, intent, wallet: { balanceRub: env5WalletRub, initialPaid: env5InitialPaid, planId: "trial5k" } });
      }
      if (url.startsWith("/api/bookings")) {
        if (url === "/api/bookings" && method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const price = Number(b.offerPrice) || 0;
          env5WalletRub = Math.max(0, env5WalletRub - price);
          const bk = Object.assign({
            id: "bk-env5-" + (env5Bookings.length + 1),
            status: "pending",
            reserved: price,
            fee: Math.round(price * 0.05),
            payout: Math.max(0, price - Math.round(price * 0.05) - Math.round(price * 0.01)),
            createdAt: Date.now()
          }, b);
          env5Bookings.unshift(bk);
          if ((env5TutorCabState.profiles || []).some((p) => p && String(p.id) === String(bk.tutorId))) {
            env5TutorCabState.bookings.unshift(bk);
          }
          return mkRes(200, { ok: true, booking: bk, wallet: { balanceRub: env5WalletRub, frozenRub: price, initialPaid: env5InitialPaid } });
        }
        if (url.startsWith("/api/bookings?")) {
          return mkRes(200, { ok: true, bookings: env5TutorCabState.bookings });
        }
        const mTele = /^\/api\/bookings\/([^/]+)\/telemost$/.exec(url);
        if (mTele && (method === "PATCH" || method === "POST")) {
          const b = JSON.parse(init.body || "{}");
          const bid = decodeURIComponent(mTele[1]);
          const hit = env5Bookings.find((x) => String(x.id) === bid) || env5Bookings[0];
          const nextTm = b.url || b.telemostUrl;
          if (hit && nextTm) hit.telemostUrl = nextTm;
          return mkRes(200, { ok: true, booking: hit || null });
        }
        const mSched = /^\/api\/bookings\/([^/]+)\/schedule$/.exec(url);
        if (mSched && (method === "PATCH" || method === "POST")) {
          const b = JSON.parse(init.body || "{}");
          const bid = decodeURIComponent(mSched[1]);
          const hit = env5Bookings.find((x) => String(x.id) === bid) || env5Bookings[0];
          if (hit) hit.schedulePlan = b.schedulePlan ? b.schedulePlan : Object.assign({ status: b.action === "accept" ? "confirmed" : "proposed" }, b);
          return mkRes(200, { ok: true, booking: hit || null });
        }
        const mDisp = /^\/api\/bookings\/([^/]+)\/dispute$/.exec(url);
        if (mDisp && method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const d = Object.assign({ id: "disp-env5-" + (env5Disputes.length + 1), bookingId: decodeURIComponent(mDisp[1]), status: "open" }, b);
          env5Disputes.unshift(d);
          return mkRes(200, { ok: true, dispute: d });
        }
        const mAcc = /^\/api\/bookings\/([^/]+)\/(accept|counter|cancel|complete)$/.exec(url);
        if (mAcc && method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const bid = decodeURIComponent(mAcc[1]);
          const op = mAcc[2];
          const hit = env5TutorCabState.bookings.find((x) => String(x.id) === bid) || env5Bookings.find((x) => String(x.id) === bid);
          if (hit) {
            if (op === "accept") {
              hit.status = "accepted";
              if (b.counterPrice) {
                hit.counterPrice = b.counterPrice;
                hit.offerPrice = Number(b.counterPrice) || hit.offerPrice;
              }
            } else if (op === "counter") {
              hit.status = "countered";
              if (b.counterPrice) hit.counterPrice = b.counterPrice;
            } else if (op === "cancel") {
              hit.status = "cancelled";
            } else if (op === "complete") {
              hit.status = "completed";
            }
          }
          return mkRes(200, { ok: true, booking: hit || null });
        }
        return mkRes(200, { ok: true });
      }
      if (url.startsWith("/api/tutor/summary")) return mkRes(200, env5TutorCabState);
      if (url.startsWith("/api/tutor/bump") && method === "POST") {
        if (env5TutorCabState.profiles[0]) {
          env5TutorCabState.profiles[0].bumpedToday = true;
          env5TutorCabState.profiles[0].lastBumpedAt = new Date().toISOString();
        }
        return mkRes(200, { ok: true, bumpedToday: true, lastBumpedAt: new Date().toISOString(), tutor: env5TutorCabState.profiles[0] || null });
      }
      if (url === "/api/tutor/npd/check-inn" && method === "POST") {
        const b = JSON.parse(init.body || "{}");
        const inn = String(b.inn || "").replace(/\D+/g, "");
        return mkRes(200, { ok: inn.length === 12, valid: inn.length === 12, inn, npdRegistered: inn.length === 12 });
      }
      if (url === "/api/tutor/profiles") {
        if (method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const newId = b.id || ("tut-srv-" + (env5TutorCabState.profiles.length + 1));
          const p = Object.assign({ published: true }, b, { id: newId });
          env5TutorCabState.profiles.unshift(p);
          return mkRes(200, { ok: true, tutor: p, profile: p, profiles: env5TutorCabState.profiles });
        }
        return mkRes(200, { ok: true, profiles: env5TutorCabState.profiles });
      }
      if (url.startsWith("/api/tutor/profiles/")) {
        const restP = url.slice("/api/tutor/profiles/".length);
        const pid = decodeURIComponent(restP.split("/")[0]);
        if (restP.endsWith("/publish") && (method === "PATCH" || method === "POST")) {
          const b = JSON.parse(init.body || "{}");
          const hit = env5TutorCabState.profiles.find((p) => String(p.id) === pid);
          if (hit) hit.published = b.published !== false;
          return mkRes(200, { ok: true, tutor: hit || null, profile: hit || null });
        }
        if (method === "DELETE") {
          env5TutorCabState.profiles = env5TutorCabState.profiles.filter((p) => String(p.id) !== pid);
          return mkRes(200, { ok: true });
        }
        if (method === "PUT") {
          const b = JSON.parse(init.body || "{}");
          const hit = env5TutorCabState.profiles.find((p) => String(p.id) === pid);
          if (hit) Object.assign(hit, b, { id: hit.id });
          return mkRes(200, { ok: true, tutor: hit || b, profile: hit || b, profiles: env5TutorCabState.profiles });
        }
        return mkRes(200, { ok: true });
      }
      if (url === "/api/tutor/profile" && method === "PUT") {
        const b = JSON.parse(init.body || "{}");
        if (env5TutorCabState.profiles[0]) Object.assign(env5TutorCabState.profiles[0], b);
        env5TutorCabState.tutor = env5TutorCabState.profiles[0];
        return mkRes(200, { ok: true, tutor: env5TutorCabState.tutor });
      }
      if (url === "/api/tutor/account" && method === "PUT") {
        const b = JSON.parse(init.body || "{}");
        env5TutorCabState.account = Object.assign({}, env5TutorCabState.account || {}, b);
        (env5TutorCabState.profiles || []).forEach((p) => {
          if (!p) return;
          if (b.city) p.city = b.city;
          if (b.timezone) p.timezone = b.timezone;
          if (b.name) p.name = b.name;
          if (b.telegram != null) p.telegramHandle = b.telegram;
          if (b.whatsapp != null) p.whatsappPhone = b.whatsapp;
        });
        return mkRes(200, { ok: true, account: env5TutorCabState.account });
      }
      if (url === "/api/tutor/payouts" && method === "POST") {
        const b = JSON.parse(init.body || "{}");
        const amt = Math.max(0, Number(b.amount) || 0);
        const row = Object.assign({ id: "out-env5-" + (env5TutorCabState.payouts.length + 1), status: "pending", createdAt: new Date().toISOString() }, b);
        env5TutorCabState.payouts.unshift(row);
        env5TutorCabState.availableRub = Math.max(0, Number(env5TutorCabState.availableRub || 0) - amt);
        env5TutorCabState.withdrawnRub = Math.max(0, Number(env5TutorCabState.withdrawnRub || 0) + amt);
        return mkRes(200, { ok: true, payout: row, summary: env5TutorCabState });
      }
      if (url === "/api/payouts/sbp-banks") return mkRes(200, { ok: true, banks: [{ id: "sber", name: "Сбербанк" }, { id: "tbank", name: "Т-Банк" }] });
      if (url.startsWith("/api/leads")) {
        if (method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const lead = Object.assign({ id: "lead-env5-" + (env5Leads.length + 1), createdAt: "Только что", mine: true }, b);
          env5Leads.unshift(lead);
          return mkRes(200, { ok: true, lead });
        }
        return mkRes(200, { ok: true, leads: env5Leads });
      }
      if (url === "/api/docs") return mkRes(200, { docs: env5Docs });
      if (url.startsWith("/api/docs/")) {
        const docName = decodeURIComponent(url.slice("/api/docs/".length));
        if (method === "PUT") env5Docs[docName] = JSON.parse(init.body);
        else if (method === "PATCH") env5Docs[docName] = deepMerge(env5Docs[docName] || {}, JSON.parse(init.body));
        return mkRes(200, { ok: true });
      }
      if (url === "/api/tutor-applications" && method === "POST") {
        const b = JSON.parse(init.body || "{}");
        return mkRes(200, { ok: true, application: Object.assign({ id: "tapp-env5-1", status: "new" }, b) });
      }
      if (url.startsWith("/api/chats")) {
        if (!url.slice("/api/chats".length) || url.startsWith("/api/chats?")) {
          return mkRes(200, { ok: true, threads: [] });
        }
        const rest = url.slice("/api/chats/".length);
        const tid = decodeURIComponent(rest.split("/")[0].split("?")[0]);
        const list = env5ChatMsgs[tid] || (env5ChatMsgs[tid] = []);
        if (rest.includes("/remind-payment") && method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const remMsg = {
            id: "msg-env5-pay-" + (list.length + 1),
            threadId: tid,
            bookingId: b.bookingId || null,
            tutorId: b.tutorId || "",
            senderRole: "tutor",
            senderName: "Преподаватель",
            body: String(b.body || "💳 Напоминание об оплате"),
            attachments: [],
            createdAt: "2026-11-24T10:00:00Z"
          };
          list.push(remMsg);
          return mkRes(200, {
            ok: true,
            threadId: tid,
            message: remMsg,
            notified: {
              deliveredChannels: ["telegram"],
              queuedInPlatform: true,
              summary: "Напоминание об оплате отправлено ученику (Telegram)"
            }
          });
        }
        if (rest.includes("/read") && method === "POST") {
          return mkRes(200, { ok: true, threadId: tid, updated: 0 });
        }
        if (rest.includes("/messages") && method === "POST") {
          const b = JSON.parse(init.body || "{}");
          const msg = {
            id: "msg-env5-" + (list.length + 1),
            threadId: tid,
            bookingId: b.bookingId || null,
            tutorId: b.tutorId || "",
            senderRole: String(b.role || "tutor"),
            senderName: "Преподаватель",
            body: String(b.body || ""),
            attachments: [],
            readByStudent: false,
            readByTutor: true,
            createdAt: "2026-11-24T10:05:00Z"
          };
          list.push(msg);
          return mkRes(200, { ok: true, threadId: tid, message: msg });
        }
        if (rest.includes("/messages") && method === "GET") {
          return mkRes(200, { ok: true, threadId: tid, messages: list.slice() });
        }
        return mkRes(200, { ok: true });
      }
      return mkRes(404, { detail: "not found" });
    };
    let env5 = installGlobals({
      host: { backend: true },
      localStorage: {},
      sessionStorage: env5SessionStorage,
      fetch: env5Fetch
    });
    const reloadEnv5 = async (hash) => {
      env5 = installGlobals({
        host: { backend: true },
        localStorage: Object.assign({}, env5.lsMap),
        sessionStorage: env5SessionStorage,
        hash: hash || "",
        fetch: env5Fetch
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(15);
    };
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);

    const sp800 = globalThis.EGE.tutors.commissionSplit(800);
    assert(sp800.total === 800 && sp800.payout === 752 && sp800.fee === 40 && sp800.sbpFee === 8 && sp800.pct === 5, "expected 5% commission split (800 -> 760 + 40)");
    assert(globalThis.EGE.tutors.SUBJECTS.length >= 28 && Array.isArray(globalThis.EGE.tutors.PREP_UNIVERSE) && Array.isArray(globalThis.EGE.tutors.LIVE_DEALS), "expected broadened 28+ directions (exam + sport + IT + creative + languages), marquee universe and live deals");
    assert(globalThis.EGE.tutors.CATALOG_TOTAL === 36 && globalThis.EGE.tutors.LIST.length >= 30, "expected 36 server catalog tutors and 30+ tutors");
    const egeSubjs = globalThis.EGE.tutors.subjectsForExam("ЕГЭ").map((s) => s.short);
    const allSubjs = globalThis.EGE.tutors.subjectsForExam("all").map((s) => s.short);
    assert(
      egeSubjs.length === 11 && egeSubjs.includes("Обществознание") && egeSubjs.includes("Литература") && egeSubjs.includes("География") &&
      !egeSubjs.includes("Программирование") && !egeSubjs.includes("Дзюдо") && !egeSubjs.includes("Вокал / Гитара") &&
      allSubjs.includes("Программирование") && allSubjs.includes("Дзюдо") && allSubjs.includes("Шахматы") && allSubjs.includes("Вокал / Гитара") &&
      allSubjs.includes("Бокс / Самбо") && allSubjs.includes("Плавание") && allSubjs.includes("Китайский язык") && allSubjs.includes("Логопед") && allSubjs.includes("Фортепиано") && allSubjs.includes("Рисование") && allSubjs.includes("Робототехника"),
      "expected ЕГЭ/ОГЭ to show all 11 school exam subjects and Все to include programming, judo, chess, vocals, boxing, swimming, chinese, speech, piano, art, robotics"
    );
    assert(globalThis.EGE.tutors.HOURS[0] === "10:00" && globalThis.EGE.tutors.HOURS[globalThis.EGE.tutors.HOURS.length - 1] === "20:00", "expected 10:00..20:00 hourly slots");
    assert(new Set(globalThis.EGE.tutors.LIST.map((t) => t.source)).size >= 3 && globalThis.EGE.tutors.LIST.every((t) => Boolean(t.source) && t.availableFrom && t.availableTo && (t.tier === "pro" ? (t.price > t.marketPrice && t.abovePct > 0 && t.aboveRub > 0) : (t.marketPrice > t.price && t.belowPct > 0 && t.belowRub > 0))), "expected multi-channel sources, window and below/above-market metadata on all tutors");

    const landHtml = env5.elements.get("main").innerHTML;
    assert(
      landHtml.includes("Передовые ИИ-модели и репетиторы по твоей цене") &&
      landHtml.includes("В Claude Opus 5.5, Fable 5.2 и GPT-6 Astra лимитов больше, чем в ChatGPT и Claude") &&
      landHtml.includes("Открыть ИИ-модели") &&
      landHtml.includes("hero-cta-primary") &&
      landHtml.includes("hero-float-card") &&
      landHtml.includes("hero-ai-models.jpg") &&
      !landHtml.includes("hero-cta-secondary") &&
      !landHtml.includes("Попробовать бета-тест") &&
      !landHtml.includes("15–30%") &&
      landHtml.includes("Лимиты больше") &&
      landHtml.includes("чем в подписке за 20$ ChatGPT") &&
      landHtml.includes('data-countup="30"') &&
      landHtml.includes("Без VPN") &&
      landHtml.includes("ChatGPT, Claude, Gemini") &&
      landHtml.includes("условия оплаты СБП"),
      "expected updated Gemini Hero CTA + AI models card, countup KPIs, and AI+tutors copy"
    );
    const heroSeen = new Set();
    for (let v = 0; v < 5; v++) {
      const curH = env5.elements.get("main").innerHTML;
      const mH1 = /class="hero-banner-h1">([^<]+)</.exec(curH);
      if (mH1) heroSeen.add(mH1[1]);
      clickAction(env5, { a: "hero-copy-next" });
      await flushMicrotasks(1);
    }
    assert(heroSeen.size === 1, "expected 1 stable Hero headline without rotation");
    // Упрощённый лендинг: Hero (чёрный фон) -> бесконечная лента анкет (8 -> 16 -> 24 -> 30, без «Конец списка») -> простая линия и 4-ссылочный футер
    const landTopHtml = landHtml.slice(0, landHtml.indexOf("</header>"));
    assert(
      !landTopHtml.includes('data-a="theme-toggle"') &&
      landTopHtml.includes('class="brand-home-link"') &&
      landTopHtml.includes('data-a="land-scroll" data-target="land-market"') &&
      readFileText("frontend/index.html").includes('data-a="brand-go-tutors"') &&
      landHtml.includes('class="land-hero-banner is-gemini-hero"') &&
      landHtml.includes('id="land-market"') &&
      landHtml.includes('class="hh-seg hh-sort-seg"') &&
      landHtml.includes("По соответствию") &&
      landHtml.includes("Дешевле") &&
      landHtml.includes("По рейтингу") &&
      !landHtml.includes("sakha-pattern") &&
      !landHtml.includes("Сөп · Предложить") &&
      landHtml.includes('class="land-plain-line"') &&
      landHtml.includes('class="land-footer is-minimal small muted"') &&
      landHtml.includes("Сообщить о баге") &&
      landHtml.includes("Сотрудничество") &&
      landHtml.includes("Условия оплаты") &&
      landHtml.includes("Публичная оферта") &&
      landHtml.includes("Возврат и эскроу") &&
      landHtml.includes("Политика конфиденциальности") &&
      landHtml.includes('href="/terms"') &&
      landHtml.includes('href="/refunds"') &&
      landHtml.includes('data-a="cookie-settings"') &&
      landHtml.includes("Реальная база преподавателей") &&
      landHtml.includes('<span class="num">36</span>') &&
      landHtml.includes('data-countup="30"') &&
      !landHtml.includes("marquee-band") &&
      !landHtml.includes('id="hero-stage-wrap"') &&
      !landHtml.includes('id="land-match"') &&
      !landHtml.includes('id="land-rates"') &&
      !landHtml.includes('id="land-savings"') &&
      !landHtml.includes('id="land-how"') &&
      !landHtml.includes('id="land-demo"') &&
      !landHtml.includes('id="land-plans"') &&
      !landHtml.includes('id="land-tutors"') &&
      !landHtml.includes('id="land-faq"') &&
      !landHtml.includes("sakha-gold-emblem"),
      "expected streamlined landing with Hero, #land-market sort bar, plain Предложить CTAs, plain divider + 4-link footer, countup attributes, and zero marketing sections below feed"
    );
    clickAction(env5, { a: "mkt-sort", v: "price_asc" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="mkt-sort" data-v="price_asc" aria-pressed="true"'), "expected sort bar click to activate Дешевле");
    clickAction(env5, { a: "mkt-sort", v: "actual" });
    await flushMicrotasks(2);
    const initialCards = landHtml.match(/<article class="card tutor-card[\s\S]*?<\/article>/g) || [];
    assert(initialCards.length === 8 && landHtml.includes('id="mkt-scroll-sentinel"'), "expected initial infinite scroll page size of 8 tutor cards + sentinel");
    clickAction(env5, { a: "mkt-load-more" });
    await flushMicrotasks(2);
    assert((env5.elements.get("main").innerHTML.match(/<article class="card tutor-card[\s\S]*?<\/article>/g) || []).length === 16, "expected 16 cards after 1st mkt-load-more");
    clickAction(env5, { a: "mkt-load-more" });
    await flushMicrotasks(2);
    assert((env5.elements.get("main").innerHTML.match(/<article class="card tutor-card[\s\S]*?<\/article>/g) || []).length === 24, "expected 24 cards after 2nd mkt-load-more");
    for (let guard = 0; guard < 10 && env5.elements.get("main").innerHTML.includes('data-a="mkt-load-more"'); guard++) {
      clickAction(env5, { a: "mkt-load-more" });
      await flushMicrotasks(2);
    }
    const page4Html = env5.elements.get("main").innerHTML;
    const allFeedCards = page4Html.match(/<article class="card tutor-card[\s\S]*?<\/article>/g) || [];
    assert(
      allFeedCards.length === globalThis.EGE.tutors.LIST.length &&
      allFeedCards.length >= 36 &&
      !page4Html.includes('id="mkt-feed-end"') &&
      !page4Html.includes("Конец списка") &&
      !page4Html.includes('data-a="mkt-load-more"') &&
      page4Html.includes("Дмитрий Волков") &&
      !page4Html.includes('class="card tutor-card is-pro"') &&
      allFeedCards.every((c) => (c.match(/class="diff-tag/g) || []).length <= 2 && !c.includes(">Онлайн<") && !c.includes("Слоты:")),
      "expected all tutor cards loaded (36+), no Конец списка banner at end of feed, uniform cards without is-pro glow, and <= 2 diff-tag pills without Онлайн/Слоты noise"
    );
    clickAction(env5, { a: "land-scroll", target: "land-market" });
    await flushMicrotasks(2);
    assert(
      env5.body.classList.contains("is-land-white"),
      "expected Подобрать click (land-scroll -> land-market) to activate gradual black-to-white class on body"
    );
    for (const sortKey of ["price_asc", "rating_desc", "actual"]) {
      clickAction(env5, { a: "mkt-sort", v: sortKey });
      await flushMicrotasks(2);
      const sortedLandHtml = env5.elements.get("main").innerHTML;
      assert(
        env5.body.classList.contains("is-land-white") &&
        sortedLandHtml.includes('class="land-page is-white-stage"') &&
        sortedLandHtml.includes('class="land-top is-scrolled-light"'),
        `expected mkt-sort=${sortKey} in white stage not to flash dark theme on landing`
      );
    }
    const loaderHtmlCheck = readFileText("frontend/index.html");
    assert(
      loaderHtmlCheck.includes('id="site-boot-loader"') &&
      loaderHtmlCheck.includes("site-loader-logo") &&
      loaderHtmlCheck.includes("siteLoaderSpin") &&
      loaderHtmlCheck.includes(">Загрузка...<") &&
      loaderHtmlCheck.includes("prefers-color-scheme: dark") &&
      loaderHtmlCheck.includes(':root:not([data-theme="light"]) .site-boot-loader') &&
      loaderHtmlCheck.includes('name="color-scheme" content="light dark"') &&
      !loaderHtmlCheck.includes("Загружаю подготовку"),
      "expected clean spinning Vektor logo loader with 'Загрузка...' and system theme background in index.html"
    );
    clickAction(env5, { a: "coop-open" });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="coop-modal-title"'), "expected coop-open to open Cooperation modal");
    clickAction(env5, { a: "coop-close" });
    await flushMicrotasks(2);
    const plansHelperHtml = globalThis.EGE.views.marketplace.plansSectionHTML({ landing: true });
    assert(
      plansHelperHtml.includes("390 ₽/мес") &&
      plansHelperHtml.includes("2 190 ₽") &&
      plansHelperHtml.includes("4 590 ₽") &&
      plansHelperHtml.includes("8 900 ₽") &&
      plansHelperHtml.includes('id="sbp-escrow-explainer"'),
      "expected plansSectionHTML helper to retain Gemini plan cards for brandbook & tests"
    );

    clickAction(env5, { a: "mkt-preset" });
    await flushMicrotasks(4);
    const presetHtml = env5.elements.get("main").innerHTML;
    assert(presetHtml.includes("Анна Соколова"), "expected English 10:00 Saturday tutor after preset");

    clickAction(env5, { a: "mkt-exam", v: "ОГЭ" });
    clickAction(env5, { a: "mkt-subj", v: "eng" });
    clickAction(env5, { a: "mkt-day", v: "all" });
    clickAction(env5, { a: "mkt-hour", v: "15:00" });
    await flushMicrotasks(4);
    assert(env5.elements.get("main").innerHTML.includes("Анна Соколова"), "expected tutor window matching for intermediate hour 15:00");

    clickAction(env5, { a: "card-offer-step", id: "tut-sokolova", step: "-50" });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("main").innerHTML, "Предложить 1 150 ₽") && !env5.elements.get("main").innerHTML.includes("Сөп · Предложить"), "expected card inline -50 step to update plain Предложить button immediately without Yakut emblem");
    clickAction(env5, { a: "card-offer-step", id: "tut-sokolova", step: "50" });
    clickAction(env5, { a: "tutor-bio-toggle", id: "tut-sokolova" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="tutor-bio-wrap is-open"'), "expected tutor-bio-toggle to expand tutor bio");

    clickAction(env5, { a: "mkt-reset" });

    // Клик «Предложить X ₽» без входа открывает окно входа/регистрации (с grabber и без крестика)
    clickAction(env5, { a: "card-bid", id: "tut-sokolova", offer: "1200" });
    await flushMicrotasks(2);
    const authPreBid = env5.elements.get("modal-root").innerHTML;
    assert(
      authPreBid.includes("is-auth-sheet") &&
      authPreBid.includes("sheet-grabber") &&
      !authPreBid.includes('aria-label="Закрыть"') &&
      authPreBid.includes('data-f="auth"') &&
      authPreBid.includes("Войдите или зарегистрируйтесь"),
      "expected card-bid while logged out to open grabber Login/Register sheet without close cross"
    );
    clickAction(env5, { a: "auth-modal-close" });
    await flushMicrotasks(2);

    clickAction(env5, { a: "book-open", id: "tut-sokolova" });
    await flushMicrotasks(2);
    const modalBefore = env5.elements.get("modal-root").innerHTML;
    assert(
      modalBefore.includes('id="book-modal-title">Анна Соколова</b>') &&
      modalBefore.includes("is-booking-sheet") &&
      modalBefore.includes("sheet-grabber") &&
      !modalBefore.includes('aria-label="Закрыть"') &&
      modalBefore.includes("tutor-modal-head") &&
      !modalBefore.includes('data-a="book-mode"') &&
      modalBefore.includes('id="bid-price"') &&
      modalBefore.includes('inputmode="numeric"') &&
      modalBefore.includes('id="bid-note"') &&
      !modalBefore.includes('id="bid-hour-range"') &&
      !modalBefore.includes('id="bid-custom-time"') &&
      !modalBefore.includes('data-a="book-exam"') &&
      !modalBefore.includes('data-a="book-format"') &&
      !modalBefore.includes("Отмена") &&
      !modalBefore.includes('data-a="go-fees"') &&
      modalBefore.includes("Отправим заявку преподавателю и напишем вам уведомление в WhatsApp, Telegram или MAX"),
      "expected bottom-sheet booking modal with grabber, no close cross, digits-only 0-99999 price input, centered Предложить CTA, and messenger note"
    );
    env5.emitDoc("input", { target: { id: "bid-price", value: "25a000", dataset: {} } });
    clickAction(env5, { a: "bid-step", step: "50" });
    clickAction(env5, { a: "bid-step", step: "-50" });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("modal-root").innerHTML, "Предложить 25 000 ₽") && env5.elements.get("modal-root").innerHTML.includes('value="25000"'), "expected digits-only 5-digit price input (25000) to work without 5000 cap");
    env5.emitDoc("input", { target: { id: "bid-price", value: "1200", dataset: {} } });
    await flushMicrotasks(1);
    clickAction(env5, { a: "bid-step", step: "-50" });
    await flushMicrotasks(2);
    const modalStepped = env5.elements.get("modal-root").innerHTML;
    assert(modalStepped.includes('value="1150"') && hasNum(modalStepped, "Предложить 1 150 ₽") && !modalStepped.includes("1 092 ₽"), "expected -50 step to update centered Предложить CTA to 1150 without Yakut logo");

    // Воронка «Предложить 1 150 ₽»: без входа -> Google / Telegram + подтверждение телефона в WhatsApp/Telegram (страна Казахстан +7 и 4 цифры) -> пополнение СБП -> заявка
    clickAction(env5, { a: "book-submit" });
    await flushMicrotasks(3);
    const authGateHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      authGateHtml.includes('data-f="auth"') &&
      authGateHtml.includes('data-a="auth-google-start"') &&
      authGateHtml.includes('data-a="auth-telegram-start"') &&
      authGateHtml.includes('data-a="auth-channel"') &&
      authGateHtml.includes("WhatsApp") &&
      authGateHtml.includes("Telegram") &&
      authGateHtml.includes("sheet-grabber"),
      "expected book-submit while logged out to open grabber auth sheet with Google, Telegram and WhatsApp/Telegram channel selector"
    );
    clickAction(env5, { a: "phone-country-toggle", scope: "auth-phone" });
    await flushMicrotasks(2);
    const countryDropHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      countryDropHtml.includes("Россия") &&
      countryDropHtml.includes("Казахстан") &&
      countryDropHtml.includes("Беларусь") &&
      countryDropHtml.includes("Другая страна"),
      "expected RU, KZ, CIS and Other country options in phone country dropdown"
    );
    clickAction(env5, { a: "phone-country-pick", scope: "auth-phone", inputId: "auth-phone", v: "KZ" });
    await flushMicrotasks(2);
    const kzInp = { id: "auth-phone", value: "+7 7011234567", dataset: { phoneScope: "auth-phone", d: "auth.phone" } };
    env5.emitDoc("input", { target: kzInp });
    assert(kzInp.value === "+7 (701) 123-45-67", `expected KZ +7 phone mask, got ${kzInp.value}`);
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "auth" }, elements: { phone: { value: kzInp.value } } }) }, preventDefault() {} });
    await flushMicrotasks(12);
    assert(env5.elements.get("modal-root").innerHTML.includes("otp-4-grid") && env5.elements.get("modal-root").innerHTML.includes("+7 (701) 123-45-67") && env5.elements.get("modal-root").innerHTML.includes("Код в WhatsApp"), "expected 4-digit WhatsApp OTP sheet after KZ phone submission");
    clickAction(env5, { a: "cv-switch-channel" });
    await flushMicrotasks(12);
    assert(
      env5.elements.get("modal-root").innerHTML.includes("Код в Telegram") &&
      env5LastPhoneSend &&
      env5LastPhoneSend.channel === "tg" &&
      !env5.elements.get("modal-root").innerHTML.includes("7391"),
      "expected cv-switch-channel to switch OTP delivery to Telegram"
    );
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "contact-verify-check" },
          elements: { d0: { value: "7" }, d1: { value: "3" }, d2: { value: "9" }, d3: { value: "1" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(20);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="bid-submit-btn"') && env5.elements.get("modal-root").innerHTML.includes('value="1150"'), "expected confirmed phone OTP to resume booking sheet with preserved 1150 ₽ offer");
    assert(
      !globalThis.document.body.dataset.fullbleed &&
      env5.elements.get("main").innerHTML.includes('id="land-market"') &&
      env5.elements.get("main").innerHTML.includes('id="mkt-q"') &&
      !env5.elements.get("main").innerHTML.includes("Поиск репетитора") &&
      !env5.elements.get("main").innerHTML.includes("Ищи репетиторов ниже рынка") &&
      env5.elements.get("tabbar").innerHTML.includes("Общение"),
      "expected proposing a price from landing to enter the student cabinet (Поиск with 5-tab bar) instead of staying on fullbleed landing"
    );

    clickAction(env5, { a: "book-submit" });
    await flushMicrotasks(3);
    const balRedirectHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      balRedirectHtml.includes("is-balance-sheet") &&
      balRedirectHtml.includes("sheet-grabber") &&
      !balRedirectHtml.includes('aria-label="Закрыть"') &&
      balRedirectHtml.includes('id="bal-modal-title"') &&
      balRedirectHtml.includes('value="1150"'),
      "expected book-submit with 0 ₽ balance to redirect to grabber SBP top-up sheet with 1150 ₽ amount"
    );
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bal-custom" }, elements: { amount: { value: "4590" } } }) }, preventDefault() {} });
    await flushMicrotasks(4);
    if (env5.elements.get("modal-root").innerHTML.includes('data-a="bal-qr-sim"')) {
      clickAction(env5, { a: "bal-qr-sim" });
      await flushMicrotasks(6);
    }
    assert(
      env5.elements.get("modal-root").innerHTML.includes('id="bid-submit-btn"') &&
      env5.elements.get("modal-root").innerHTML.includes('value="1150"'),
      "expected topping up 4 590 ₽ by SBP to restore booking sheet with preserved 1150 ₽ offer"
    );

    clickAction(env5, { a: "book-submit" });
    await flushMicrotasks(4);
    assert(!env5.elements.get("modal-root").innerHTML.trim(), "expected booking modal closed after funded submit");
    const bookSideToast = env5.elements.get("toast");
    assert(
      bookSideToast.className === "toast is-side" &&
      bookSideToast.innerHTML.includes("Предложение передано преподавателю") &&
      bookSideToast.innerHTML.includes("Написали ему в мессенджер (WhatsApp, Telegram, MAX)") &&
      bookSideToast.innerHTML.includes("мы напишем вам уведомление в WhatsApp, Telegram или MAX"),
      "expected side notification promising student notification in WhatsApp, Telegram, or MAX"
    );
    const homePendingHtml = env5.elements.get("main").innerHTML;
    assert(
      homePendingHtml.includes('id="home-bids-section"') &&
      homePendingHtml.includes("is-just-sent") &&
      globalThis.EGE.fx &&
      typeof globalThis.EGE.fx.spawnBidLaunchFx === "function" &&
      typeof globalThis.EGE.fx.playBidSentFx === "function" &&
      hasNum(env5.elements.get("top-balance-slot").innerHTML, "3 440") &&
      !homePendingHtml.includes("home-bid-seg") &&
      !homePendingHtml.includes('data-a="home-bid-filter"') &&
      homePendingHtml.includes("bids-mini-pill") &&
      homePendingHtml.includes("tutor-card") &&
      homePendingHtml.includes("tutor-name-line") &&
      homePendingHtml.includes("tutor-bio-wrap") &&
      homePendingHtml.includes("Ожидаем ответ преподавателя") &&
      !homePendingHtml.includes('data-a="mkt-sim-accept"') &&
      homePendingHtml.includes(">Отменить<") &&
      homePendingHtml.includes("https://telemost.yandex.ru/j/") &&
      homePendingHtml.includes("Яндекс Телемост · Подключиться") &&
      homePendingHtml.includes("будет передана преподавателю сама (WhatsApp или Telegram-бот)") &&
      homePendingHtml.includes('data-a="bid-telemost-edit"') &&
      !homePendingHtml.includes("Добавить ссылку на Яндекс Телемост") &&
      !homePendingHtml.includes("Главный срок") &&
      !homePendingHtml.includes("Быстрый переход"),
      "expected book-submit to land straight on Главная with 3 440 ₽ balance, auto-generated unified Telemost link & auto-send note, 1-line filter seg, tutor card"
    );
    clickAction(env5, { a: "go", v: "market" });
    await flushMicrotasks(2);
    const marketAfterBidHtml = env5.elements.get("main").innerHTML;
    assert(
      !marketAfterBidHtml.includes('id="student-bookings-table"') &&
      !marketAfterBidHtml.includes("Мои заявки"),
      "expected /market not to render duplicate Мои заявки section"
    );
    const gridStart = marketAfterBidHtml.indexOf('id="mkt-tutor-grid"');
    const gridEnd = marketAfterBidHtml.indexOf('class="mkt-foot-bal"');
    const gridSlice = gridStart >= 0 ? marketAfterBidHtml.slice(gridStart, gridEnd > gridStart ? gridEnd : undefined) : "";
    assert(!gridSlice.includes("Предложено "), "expected tutors with existing active offers not to appear inside Поиск #mkt-tutor-grid");
    clickAction(env5, { a: "go", v: "home" });
    await flushMicrotasks(2);
    const homeDirectBidsHtml = env5.elements.get("main").innerHTML;
    assert(
      homeDirectBidsHtml.includes('id="home-bids-section"') &&
      !homeDirectBidsHtml.includes("home-bid-seg") &&
      !homeDirectBidsHtml.includes("Ожидают (") &&
      !homeDirectBidsHtml.includes("Ответили (") &&
      homeDirectBidsHtml.includes("bids-mini-pill"),
      "expected Главная -> Отклики to render bids directly without redundant Все / Ожидают / Ответили filter seg"
    );

    const acceptIdMatch = /data-a="bid-telemost-edit" data-id="([^"]+)"/.exec(homePendingHtml);
    assert(acceptIdMatch, "expected bid card on Главная with bid-telemost-edit id");
    clickAction(env5, { a: "bid-telemost-edit", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-f="bid-telemost"'), "expected inline Yandex Telemost form to open");
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bid-telemost", id: acceptIdMatch[1] }, elements: { url: { value: "" } } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Укажите ссылку Яндекс Телемост"), "expected empty Telemost submit to show validation error without clearing unified room");
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bid-telemost", id: acceptIdMatch[1] }, elements: { url: { value: "https://telemost.yandex.ru/j/12345678901234" } } }) }, preventDefault() {} });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("main").innerHTML.includes("Яндекс Телемост · Подключиться") &&
      env5.elements.get("main").innerHTML.includes("bid-telemost-edit") &&
      env5.elements.get("main").innerHTML.includes("Изменить ссылку") &&
      env5.elements.get("main").innerHTML.includes("https://telemost.yandex.ru/j/12345678901234"),
      "expected saved Yandex Telemost link and full-width Изменить ссылку button on Главная bid card"
    );
    clickAction(env5, { a: "bid-telemost-gen", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    const regeneratedHtml = env5.elements.get("main").innerHTML;
    const tmHrefMatch = /href="(https:\/\/telemost\.yandex\.ru\/j\/[^"]+)"/.exec(regeneratedHtml);
    assert(tmHrefMatch && tmHrefMatch[1] !== "https://telemost.yandex.ru/j/12345678901234", "expected 1-click Yandex Telemost link generator to update unified room URL");

    const notifsBeforeAccept = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    if (env5Bookings[0]) {
      env5Bookings[0].id = acceptIdMatch[1];
      env5Bookings[0].status = "accepted";
      env5Bookings[0].schedulePlan = { status: "needs_pick", dows: [3, 4], hour: "16:00", weekly: true };
    }
    await reloadEnv5("#bids");
    if (env5.elements.get("modal-root").innerHTML.includes("Выберите рабочий режим")) {
      clickAction(env5, { a: "ws-mode-pick", mode: "student" });
      await flushMicrotasks(6);
    }
    const homeAcceptedHtml = env5.elements.get("main").innerHTML;
    const notifsAfterAccept = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    assert(
      notifsAfterAccept <= notifsBeforeAccept &&
      !env5.elements.get("toast").innerHTML.includes("Преподаватель подтвердил занятие") &&
      !homeAcceptedHtml.includes('data-a="home-bid-filter"') &&
      homeAcceptedHtml.includes("Ответил") &&
      homeAcceptedHtml.includes("home-bid-status is-accepted") &&
      homeAcceptedHtml.includes("home-bid-status-ico") &&
      homeAcceptedHtml.includes("Преподаватель ответил") &&
      homeAcceptedHtml.includes("Написали вам в СМС") &&
      homeAcceptedHtml.includes(`data-sched-box="${acceptIdMatch[1]}"`) &&
      homeAcceptedHtml.includes('data-hour="23:00"') &&
      homeAcceptedHtml.includes("Выберите дни и время") &&
      homeAcceptedHtml.includes("btn-msg is-wa") &&
      homeAcceptedHtml.includes("btn-msg is-tg is-disabled") &&
      homeAcceptedHtml.includes("btn-msg is-max is-disabled"),
      "expected Главная accepted card to show accepted status, keep card visible, open 1-7 day 10:00-23:00 schedule picker and show active WhatsApp + greyed Telegram/MAX"
    );

    const parsedCheck = globalThis.EGE.tutors.LIST.filter((t) => !t.fromCabinet);
    assert(
      parsedCheck.length > 0 &&
      parsedCheck.every((t) => t.availableChannels && t.availableChannels.wa && !t.availableChannels.tg && !t.availableChannels.max),
      "expected parsed catalog tutors to expose availableChannels={wa:true,tg:false,max:false}"
    );

    for (const dow of ["1", "2", "3", "4", "5", "6", "0"]) {
      const curHtml = env5.elements.get("main").innerHTML;
      const isAlreadyOn = new RegExp(`data-a="bid-sched-day" data-id="${acceptIdMatch[1]}" data-dow="${dow}" aria-pressed="true"`).test(curHtml);
      if (!isAlreadyOn) {
        clickAction(env5, { a: "bid-sched-day", id: acceptIdMatch[1], dow });
        await flushMicrotasks(2);
      }
    }
    assert(
      env5.elements.get("main").innerHTML.includes("Все 7 дней") &&
      env5.elements.get("main").innerHTML.includes("каждый день"),
      "expected selecting all 7 days to show 'Все 7 дней' and Bot phrase 'каждый день'"
    );
    for (const offDow of ["2", "5", "6", "0"]) {
      clickAction(env5, { a: "bid-sched-day", id: acceptIdMatch[1], dow: offDow });
      await flushMicrotasks(2);
    }
    clickAction(env5, { a: "bid-sched-hour", id: acceptIdMatch[1], hour: "23:00" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes("3 дня") &&
      env5.elements.get("main").innerHTML.includes("в 23:00 в понедельник, среду и четверг каждую неделю"),
      "expected 3-day selection with 23:00 to format 'в 23:00 в понедельник, среду и четверг каждую неделю'"
    );
    clickAction(env5, { a: "bid-sched-day", id: acceptIdMatch[1], dow: "1" });
    clickAction(env5, { a: "bid-sched-hour", id: acceptIdMatch[1], hour: "16:00" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes("в 16:00 в среду и четверг каждую неделю"),
      "expected weekly schedule picker to format Bot phrase 'в 16:00 в среду и четверг каждую неделю'"
    );
    const notifsBeforeSchedSend = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    clickAction(env5, { a: "bid-sched-send", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    const afterSchedHtml = env5.elements.get("main").innerHTML;
    const notifsAfterSchedSend = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    assert(
      notifsAfterSchedSend === notifsBeforeSchedSend &&
      afterSchedHtml.includes("is-just-confirmed") &&
      afterSchedHtml.includes("График закреплён") &&
      afterSchedHtml.includes("график закреплён в «Календаре»") &&
      env5.elements.get("toast").textContent.includes("«Календаре»") &&
      !afterSchedHtml.includes("выберите дни ниже"),
      "expected bid-sched-send to auto-confirm weekly schedule immediately without pushing bell notification and update status subtitle"
    );
    clickAction(env5, { a: "bid-sched-alt-sim", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes("Преподаватель предложил другие даты"),
      "expected bid-sched-alt-sim to show tutor counter-proposed dates"
    );
    clickAction(env5, { a: "bid-sched-accept-alt", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    const homeConfirmedHtml = env5.elements.get("main").innerHTML;
    assert(
      homeConfirmedHtml.includes("График закреплён") &&
      homeConfirmedHtml.includes('data-a="reviews-open"') &&
      homeConfirmedHtml.includes(`data-a="review-open" data-id="${acceptIdMatch[1]}"`) &&
      homeConfirmedHtml.includes(`data-a="dispute-open" data-id="${acceptIdMatch[1]}"`),
      "expected bid-sched-accept-alt to confirm weekly dates and render reviews/review/dispute buttons"
    );

    // Реальные отзывы, пересчёт рейтинга и спор по гарантии возврата
    const sokTutor = globalThis.EGE.tutors.LIST.find((t) => t.id === "tut-sokolova");
    assert(Boolean(sokTutor), "expected tut-sokolova in TDATA.LIST");
    clickAction(env5, { a: "reviews-open", id: "tut-sokolova" });
    await flushMicrotasks(2);
    const revsModalHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      revsModalHtml.includes('id="reviews-modal-title"') &&
      revsModalHtml.includes("rev-summary-head") &&
      revsModalHtml.includes("rev-bars"),
      "expected reviews-open to open tutor reviews sheet with rating breakdown bars"
    );
    clickAction(env5, { a: "reviews-close" });
    await flushMicrotasks(2);

    const revTutMatch = /data-a="reviews-open" data-id="([^"]+)"/.exec(homeConfirmedHtml);
    const revTutId = revTutMatch ? revTutMatch[1] : "tut-sokolova";
    const revTutObj = globalThis.EGE.tutors.LIST.find((t) => t.id === revTutId);
    const revCountBefore = Number(revTutObj ? revTutObj.reviews : 0);

    clickAction(env5, { a: "reviews-open", id: revTutId });
    await flushMicrotasks(2);
    const revsEligibleHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      revsEligibleHtml.includes('id="reviews-modal-title"') &&
      revsEligibleHtml.includes(`class="btn" data-a="review-open"`) &&
      revsEligibleHtml.includes("Оставить отзыв") &&
      !revsEligibleHtml.includes("Выбрать время"),
      "expected eligible reviews modal footer to show only single primary Оставить отзыв CTA without Выбрать время"
    );
    clickAction(env5, { a: "reviews-close" });
    await flushMicrotasks(2);

    clickAction(env5, { a: "review-open", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="review-modal-title"'), "expected review-open to render rating form modal");
    clickAction(env5, { a: "review-star", star: "4" });
    clickAction(env5, { a: "review-tag", tag: "Понятно объясняет" });
    env5.emitDoc("input", { target: { id: "review-comment", value: "Отличный разбор и структура урока", dataset: {} } });
    clickAction(env5, { a: "review-submit" });
    await flushMicrotasks(3);
    assert(
      !env5.elements.get("modal-root").innerHTML.includes('id="review-modal-title"') &&
      Number(revTutObj.reviews) === revCountBefore + 1 &&
      globalThis.EGE.tutors.getTutorReviews(revTutId).some((r) => r.comment.includes("Отличный разбор")) &&
      env5.elements.get("main").innerHTML.includes("Ваша оценка 4"),
      "expected review-submit to increment tutor reviews, persist review, and show Ваша оценка 4 on booking"
    );

    clickAction(env5, { a: "dispute-open", id: acceptIdMatch[1] });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="dispute-modal-title"'), "expected dispute-open to render dispute guarantee modal");
    clickAction(env5, { a: "dispute-submit" });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes("минимум 4 символа"), "expected empty dispute-submit to require >= 4 chars comment");
    env5.emitDoc("input", { target: { id: "dispute-comment", value: "Первый урок не подошёл по формату", dataset: {} } });
    clickAction(env5, { a: "dispute-submit" });
    await flushMicrotasks(3);
    assert(
      !env5.elements.get("modal-root").innerHTML.includes('id="dispute-modal-title"') &&
      env5.elements.get("main").innerHTML.includes("Спор на проверке"),
      "expected valid dispute-submit to open dispute and display Спор на проверке status chip"
    );

    clickAction(env5, { a: "go", v: "study" });
    await flushMicrotasks(3);
    const studyWithCardsHtml = env5.elements.get("main").innerHTML;
    assert(
      !studyWithCardsHtml.includes('id="study-overview-cards"') &&
      studyWithCardsHtml.includes('id="study-week-strip"') &&
      !studyWithCardsHtml.includes('class="card pad stack study-cal-card" id="study-week-strip"') &&
      (studyWithCardsHtml.match(/class="study-week-day-btn/g) || []).length === 7 &&
      studyWithCardsHtml.includes('class="swd-cnt num"') &&
      studyWithCardsHtml.includes('class="study-lesson-card"') &&
      studyWithCardsHtml.includes('class="study-lesson-pills"') &&
      studyWithCardsHtml.includes("Яндекс Телемост") &&
      studyWithCardsHtml.includes(tmHrefMatch[1]) &&
      studyWithCardsHtml.includes("будет передана преподавателю сама (WhatsApp или Telegram-бот)") &&
      !studyWithCardsHtml.includes("Яндекс Телемост · добавить") &&
      studyWithCardsHtml.includes("Отменить занятие") &&
      studyWithCardsHtml.includes("is-hold-add") &&
      studyWithCardsHtml.includes('data-hold-ch="wa"') &&
      studyWithCardsHtml.includes('data-hold-ch="tg"') &&
      !studyWithCardsHtml.includes("Главный срок") &&
      !studyWithCardsHtml.includes("Быстрый переход") &&
      studyWithCardsHtml.includes("Телемост") &&
      !studyWithCardsHtml.includes("Ваших записей к преподавателям") &&
      !studyWithCardsHtml.includes("study-tabs-rail") &&
      !studyWithCardsHtml.includes("Подобрать ещё") &&
      !studyWithCardsHtml.includes('data-a="study-subj"') &&
      !studyWithCardsHtml.includes('id="study-schedule-table"') &&
      !studyWithCardsHtml.includes("Запланированные уроки") &&
      studyWithCardsHtml.includes('id="study-billing-notice"'),
      "expected 7-day strip without #study-schedule-table/filters/sub-tabs/Подобрать ещё, top billing notice, daily card with single-line swipe pills, hold on WA/TG/MAX, Telemost & cancel"
    );
    const computeBillingFn = globalThis.EGE.views.marketplace.computeStudyWeekBilling;
    assert(typeof computeBillingFn === "function", "expected computeStudyWeekBilling export on EGE.views.marketplace");
    const sampleBk = { id: "bk-test", reserved: 1500, schedulePlan: { status: "confirmed", dows: [3, 5] } };
    const sampleRows = [
      { id: "r1", dayShort: "Ср", hour: "16:00", tutorName: "Тест", subjectName: "Математика", offerPrice: 1500, booking: sampleBk },
      { id: "r2", dayShort: "Пт", hour: "16:00", tutorName: "Тест", subjectName: "Математика", offerPrice: 1500, booking: sampleBk }
    ];
    const billW0 = computeBillingFn({ balance: 500 }, sampleRows, 0);
    assert(
      billW0.lessonCount === 2 && billW0.totalCost === 3000 && billW0.coveredByReserve === 1500 && billW0.neededFromBalance === 1500 && billW0.deficit === 1000,
      "expected week 0 billing to deduct frozen escrow reserve once across 2 weekly lessons and compute deficit"
    );
    const billW1 = computeBillingFn({ balance: 500 }, sampleRows, 1);
    assert(
      billW1.coveredByReserve === 0 && billW1.neededFromBalance === 3000 && billW1.deficit === 2500,
      "expected week 1 recurring billing not to double-credit initial booking reserve"
    );
    clickAction(env5, { a: "study-billing-toggle" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes('id="study-billing-details"') &&
      env5.elements.get("main").innerHTML.includes("Почему такая сумма:"),
      "expected Подробнее button on multi-lesson week in study view to expand explanation"
    );
    clickAction(env5, { a: "bal-open", amount: "2180", reason: "На этой неделе у вас 2 урока на 4 360 ₽. Не хватает 2 180 ₽." });
    await flushMicrotasks(2);
    const prefillBalHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      prefillBalHtml.includes('id="bal-custom-amount"') &&
      prefillBalHtml.includes('value="2180"') &&
      prefillBalHtml.includes("На этой неделе у вас 2 урока на 4 360 ₽"),
      "expected bal-open with data-amount & data-reason from study billing notice to prefill amount and show reason"
    );
    clickAction(env5, { a: "bal-close" });
    await flushMicrotasks(2);

    const otherDayMatch = /data-a="study-day-pick" data-iso="([^"]+)" aria-pressed="false"/.exec(studyWithCardsHtml);
    assert(otherDayMatch, "expected unselected weekday button in #study-week-strip");
    clickAction(env5, { a: "study-day-pick", iso: otherDayMatch[1] });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes(`data-a="study-day-pick" data-iso="${otherDayMatch[1]}" aria-pressed="true"`),
      "expected study-day-pick to switch active day in 7-day calendar strip"
    );
    const lessonDayMatch = /data-a="study-day-pick" data-iso="([^"]+)"[^>]*>[\s\S]*?<span class="swd-cnt/.exec(studyWithCardsHtml);
    if (lessonDayMatch) {
      clickAction(env5, { a: "study-day-pick", iso: lessonDayMatch[1] });
      await flushMicrotasks(2);
    }

    clickAction(env5, { a: "study-week-step", delta: "-1" });
    await flushMicrotasks(2);
    const studyPastHtml = env5.elements.get("main").innerHTML;
    assert(
      studyPastHtml.includes("Прошлая неделя") &&
      studyPastHtml.includes("study-week-days is-past-week") &&
      studyPastHtml.includes("Прошедшая неделя") &&
      studyPastHtml.includes("✓ Проведён") &&
      !studyPastHtml.includes('id="study-billing-notice"'),
      "expected stepping study calendar backward to show greyed Прошлая неделя with past lessons and no billing notice"
    );
    clickAction(env5, { a: "study-week-step", delta: "1" });
    await flushMicrotasks(2);
    const studyGcalHtml = env5.elements.get("main").innerHTML;
    assert(studyGcalHtml.includes("Эта неделя") && studyGcalHtml.includes('id="study-billing-notice"'), "expected stepping forward from past week to return to Эта неделя");
    assert(
      studyGcalHtml.includes('id="study-gcal-week"') &&
      studyGcalHtml.includes("tc-gcal-topbar") &&
      studyGcalHtml.includes("tc-cal-mobile-head") &&
      studyGcalHtml.includes("+ Добавить") &&
      !studyGcalHtml.includes("Найти репетитора") &&
      studyGcalHtml.includes("tc-gcal-mini") &&
      studyGcalHtml.includes("Мои уроки") &&
      studyGcalHtml.includes("События и задачи") &&
      studyGcalHtml.includes(">01:00<") &&
      studyGcalHtml.includes(">23:00<") &&
      studyGcalHtml.includes(">24:00<") &&
      studyGcalHtml.includes('class="tc-gcal-ev is-student'),
      "expected student study calendar to render full Google Calendar week grid with mini-month, sources, and 24h grid"
    );

    // Quick-add custom task in student Google Calendar and verify toggle + view switch
    const firstDayMatch = studyGcalHtml.match(/data-a="study-day-pick"\s+data-iso="([^"]+)"/);
    const targetIso = firstDayMatch ? firstDayMatch[1] : "2026-11-24";
    clickAction(env5, { a: "study-cal-open-add", iso: targetIso, hour: "16:00" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes('data-f="study-cal-add"'), "expected student quick-add calendar popover to open");
    clickAction(env5, { a: "study-cal-add-type", type: "task" });
    await flushMicrotasks(1);
    env5.emitDoc("submit", {
      target: {
        closest: (sel) => (sel && sel.includes("form") ? {
          dataset: { f: "study-cal-add" },
          elements: {
            title: { value: "Подготовка к пробнику" },
            hour: { value: "16:00" },
            endHour: { value: "17:30" },
            location: { value: "Онлайн" },
            note: { value: "" },
            videoUrl: { value: "" }
          }
        } : null)
      },
      preventDefault() {}
    });
    await flushMicrotasks(2);
    const afterAddHtml = env5.elements.get("main").innerHTML;
    assert(
      afterAddHtml.includes("Подготовка к пробнику") &&
      afterAddHtml.includes('class="study-day-panel') &&
      !afterAddHtml.includes('data-f="study-cal-add"'),
      "expected submitted student task to render in calendar grid and day panel"
    );
    assert(afterAddHtml.includes("tc-gcal-ev-resize") && afterAddHtml.includes('data-gcal-ev-resize="1"') && !afterAddHtml.includes("data-gcal-ev-resize-top"), "expected selected student calendar event to expose bottom-only resize handle");
    const stuEvSeg = afterAddHtml.split('data-ev-key="ev:').slice(1)[0] || "";
    const stuEvId = stuEvSeg.split('"')[0];
    assert(Boolean(stuEvId), "expected student custom event key to be exposed");
    assert(
      typeof globalThis.EGE.views.marketplace.updateStudyCalEventSchedule === "function" &&
      globalThis.EGE.views.marketplace.updateStudyCalEventSchedule({ evKey: `ev:${stuEvId}`, startMin: 16 * 60, endMin: 18 * 60, mode: "resize" }),
      "expected resizing student custom event duration via updateStudyCalEventSchedule to succeed"
    );
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("16:00–18:00"), "expected resized student custom event time range 16:00–18:00");
    const nextStuDayIso = (studyGcalHtml.match(/data-a="study-day-pick"\s+data-iso="([^"]+)"/g) || []).map((s) => s.match(/data-iso="([^"]+)"/)[1]).find((iso) => iso && iso !== targetIso) || targetIso;
    assert(
      globalThis.EGE.views.marketplace.updateStudyCalEventSchedule({ evKey: `ev:${stuEvId}`, dayIso: nextStuDayIso, startMin: 11 * 60, endMin: 13 * 60, mode: "move" }),
      "expected moving student custom event via updateStudyCalEventSchedule to succeed"
    );
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("11:00–13:00"), "expected moved student custom event time range 11:00–13:00");
    assert(
      globalThis.EGE.gcal &&
      globalThis.EGE.gcal.parseEndTimeToMinutes("01:15+1", 23 * 60 + 30) === 1515 &&
      globalThis.EGE.gcal.formatEndValue(1515) === "01:15+1" &&
      globalThis.EGE.gcal.formatRangeLabel(23 * 60 + 30, 1515) === "23:30–01:15 (+1 д.)",
      "expected EGE.gcal overnight helpers to parse and format cross-midnight end times"
    );
    const stuOverDayIso = (studyGcalHtml.match(/data-a="study-day-pick"\s+data-iso="([^"]+)"/g) || []).map((s) => s.match(/data-iso="([^"]+)"/)[1])[1] || targetIso;
    assert(
      globalThis.EGE.views.marketplace.updateStudyCalEventSchedule({ evKey: `ev:${stuEvId}`, dayIso: stuOverDayIso, startMin: 23 * 60 + 30, endMin: 25 * 60 + 15, mode: "move" }),
      "expected moving student event across midnight via updateStudyCalEventSchedule to succeed"
    );
    await flushMicrotasks(1);
    const stuOverHtml = env5.elements.get("main").innerHTML;
    assert(
      stuOverHtml.includes("is-spans-next") &&
      stuOverHtml.includes("is-cont-from-prev") &&
      stuOverHtml.includes("23:30–01:15 (+1 д.)") &&
      stuOverHtml.includes("00:00–01:15"),
      "expected student overnight event to render split primary (.is-spans-next) and next-day (.is-cont-from-prev) cards"
    );

    const toggleTaskMatch = afterAddHtml.match(/data-a="study-cal-ev-toggle"[^>]*data-id="([^"]+)"/);
    assert(toggleTaskMatch, "expected study-cal-ev-toggle button in student inspector");
    clickAction(env5, { a: "study-cal-ev-toggle", id: toggleTaskMatch[1] });
    await flushMicrotasks(1);
    const toggledTaskHtml = env5.elements.get("main").innerHTML;
    assert(
      toggledTaskHtml.includes("✓ Задача выполнена") &&
      toggledTaskHtml.includes("is-done"),
      "expected toggling student calendar task to mark it done"
    );
    clickAction(env5, { a: "study-cal-ev-del", id: toggleTaskMatch[1] });
    await flushMicrotasks(1);
    assert(!env5.elements.get("main").innerHTML.includes("Подготовка к пробнику"), "expected deleting student calendar task to remove it");
    clickAction(env5, { a: "study-gcal-view", v: "list" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes('tc-gcal-shell is-mode-list'), "expected student calendar list mode to set is-mode-list");
    clickAction(env5, { a: "study-gcal-view", v: "week" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes('tc-gcal-shell is-mode-week') && env5.elements.get("main").innerHTML.includes('id="study-gcal-week"'), "expected returning to week mode to restore #study-gcal-week");

    const holdMatch = /data-hold-ch="tg" data-tutor-id="([^"]*)" data-tutor-name="([^"]*)"/.exec(studyWithCardsHtml);
    assert(holdMatch, "expected data-hold-ch='tg' button metadata on greyed Telegram pill");
    clickAction(env5, { a: "tutor-contact-open", tutorId: holdMatch[1], tutorName: holdMatch[2], holdCh: "tg" });
    await flushMicrotasks(2);
    const tcModalHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      tcModalHtml.includes('data-f="tutor-contact-save"') &&
      tcModalHtml.includes("is-sheet-back") &&
      tcModalHtml.includes("sheet-grabber"),
      "expected hold-to-add Telegram bottom-sheet grabber modal"
    );
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "tutor-contact-save" },
          elements: { contact: { value: "@sokolova_bio" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(3);
    const afterTgSaveHtml = env5.elements.get("main").innerHTML;
    assert(
      !env5.elements.get("modal-root").innerHTML.trim() &&
      afterTgSaveHtml.includes("https://t.me/sokolova_bio") &&
      afterTgSaveHtml.includes('class="btn-msg is-tg is-hold-add"') &&
      !afterTgSaveHtml.includes("btn-msg is-tg is-disabled"),
      "expected saving @sokolova_bio via hold modal to activate Telegram link (while keeping hold-to-edit) in Расписание"
    );

    // Hold-to-edit on already active WhatsApp pill updates wa.me link immediately
    const holdWaMatch = /class="btn-msg is-wa is-hold-add"[^>]*data-hold-ch="wa" data-tutor-id="([^"]*)" data-tutor-name="([^"]*)"/.exec(afterTgSaveHtml);
    assert(holdWaMatch, "expected active WhatsApp pill to carry is-hold-add and data-hold-ch='wa'");
    clickAction(env5, { a: "tutor-contact-open", tutorId: holdWaMatch[1], tutorName: holdWaMatch[2], holdCh: "wa" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("modal-root").innerHTML.includes("Изменить WhatsApp преподавателя") &&
      env5.elements.get("modal-root").innerHTML.includes('data-a="phone-country-toggle" data-scope="tc-contact"'),
      "expected hold modal on active WhatsApp pill to open Изменить WhatsApp преподавателя with region selector"
    );
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "tutor-contact-save" },
          elements: { contact: { value: "8 (914) 555-44-33" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("main").innerHTML.includes("https://wa.me/79145554433"),
      "expected saving WhatsApp phone via hold modal to update active wa.me URL"
    );

    clickAction(env5, { a: "go", v: "market" });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("main").innerHTML.includes("Отправим преподавателю в WhatsApp"),
      "expected /market search cards for parsed tutors to say 'Отправим преподавателю в WhatsApp'"
    );

    clickAction(env5, { a: "mkt-cancel-book", id: acceptIdMatch[1] });
    await flushMicrotasks(4);
    const afterCancelHtml = env5.elements.get("main").innerHTML;
    assert(hasNum(afterCancelHtml, "4 590 ₽"), "expected balance restored to 4 590 ₽ on tutor cancel/switch");

    clickAction(env5, { a: "filter-open" });
    await flushMicrotasks(2);
    const filterSheet = env5.elements.get("modal-root").innerHTML;
    assert(
      filterSheet.includes("is-fullscreen-sheet") &&
      filterSheet.includes("is-filter-drawer") &&
      filterSheet.includes("is-filter-back") &&
      filterSheet.includes("sheet-grabber") &&
      filterSheet.includes("filter-close-btn") &&
      filterSheet.includes('aria-label="Закрыть фильтры"') &&
      filterSheet.includes("filter-sheet-foot") &&
      filterSheet.includes('data-a="mkt-reset"') &&
      filterSheet.includes('id="filter-submit-btn"') &&
      filterSheet.indexOf("filter-reset-btn") < filterSheet.indexOf("filter-apply-btn") &&
      filterSheet.includes("Подняты за последнюю неделю") &&
      filterSheet.includes('data-a="mkt-price-custom"') &&
      !filterSheet.includes("Время занятия") &&
      !filterSheet.includes("День недели") &&
      filterSheet.includes("Показать"),
      "expected filter drawer with right-side drawer classes, close cross, footer Reset (left) + Apply (right), weekly freshness, expanded price presets + Своя, and without time/day sections"
    );
    clickAction(env5, { a: "mkt-exam", v: "ЕГЭ" });
    await flushMicrotasks(2);
    const filterEge = env5.elements.get("modal-root").innerHTML;
    assert(filterEge.includes("Обществознание") && filterEge.includes("География") && !filterEge.includes("Дзюдо") && !filterEge.includes("Программирование"), "expected ЕГЭ filter sheet to display exam subjects only");
    clickAction(env5, { a: "mkt-exam", v: "all" });
    await flushMicrotasks(2);
    const filterCollapsed = env5.elements.get("modal-root").innerHTML;
    assert(
      filterCollapsed.includes('data-a="mkt-subj-more"') &&
      filterCollapsed.includes("Подробнее (+") &&
      filterCollapsed.includes("Дзюдо") &&
      filterCollapsed.includes("Шахматы") &&
      !filterCollapsed.includes('id="mkt-subj-q"'),
      "expected collapsed filter sheet in Все mode to show preview chips + Подробнее (+N) button"
    );
    clickAction(env5, { a: "mkt-subj-more" });
    await flushMicrotasks(2);
    const filterExpanded = env5.elements.get("modal-root").innerHTML;
    assert(
      filterExpanded.includes('id="mkt-subj-q"') &&
      filterExpanded.includes("Свернуть") &&
      filterExpanded.includes("Спорт и движение") &&
      filterExpanded.includes("Плавание") &&
      filterExpanded.includes("Бокс / Самбо"),
      "expected clicking Подробнее to expand categorized direction list and search input"
    );
    env5.emitDoc("input", { target: { id: "mkt-subj-q", value: "китай", dataset: {} } });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("modal-root").innerHTML.includes("Китайский язык") &&
      !env5.elements.get("modal-root").innerHTML.includes("Плавание"),
      "expected live direction search to filter catalog to matching directions"
    );
    env5.emitDoc("input", { target: { id: "mkt-subj-q", value: "Скейтбординг", dataset: {} } });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("modal-root").innerHTML.includes('data-a="mkt-subj-add"') &&
      env5.elements.get("modal-root").innerHTML.includes("Выбрать и добавить"),
      "expected unknown query in direction search to offer adaptive orchestrator add action"
    );
    clickAction(env5, { a: "mkt-subj-add" });
    await flushMicrotasks(2);
    const addedDir = globalThis.EGE.tutors.SUBJECTS.find((s) => s.short === "Скейтбординг");
    assert(
      Boolean(addedDir && addedDir.autoAdded && addedDir.source === "orchestrator") &&
      globalThis.EGE.tutors.subjectsForExam("ЕГЭ").length === 11 &&
      env5.elements.get("modal-root").innerHTML.includes("Скейтбординг") &&
      env5.elements.get("main").innerHTML.includes("Скейтбординг ×"),
      "expected mkt-subj-add to register direction adaptively with orchestrator tag, select it, and keep 11 ЕГЭ subjects"
    );
    globalThis.EGE.tutors.syncDirections([{ id: "calligraphy", name: "Каллиграфия", short: "Каллиграфия", source: "orchestrator", tutorCount: 2 }]);
    assert(
      globalThis.EGE.tutors.SUBJECTS.filter((s) => s.short === "Каллиграфия").length === 1,
      "expected syncDirections to adaptively register orchestrator direction without duplicates"
    );
    clickAction(env5, { a: "mkt-subj-more" });
    await flushMicrotasks(2);
    assert(!env5.elements.get("modal-root").innerHTML.includes('id="mkt-subj-q"'), "expected Свернуть to collapse direction finder");
    const sheetBodyMock = env5.elements.get("modal-root").querySelector(".sheet-body");
    assert(sheetBodyMock, "expected .sheet-body inside open filter modal");
    sheetBodyMock.scrollTop = 340;
    clickAction(env5, { a: "mkt-format", v: "Онлайн" });
    clickAction(env5, { a: "mkt-city", v: "Якутск" });
    clickAction(env5, { a: "mkt-price", v: "1200" });
    await flushMicrotasks(3);
    const preservedSheetBody = env5.elements.get("modal-root").querySelector(".sheet-body");
    assert(preservedSheetBody && preservedSheetBody.scrollTop === 340, "expected filter modal .sheet-body scrollTop to stay at 340 across filter button clicks and async re-renders");
    clickAction(env5, { a: "mkt-price-custom" });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="mkt-price-min"') && env5.elements.get("modal-root").innerHTML.includes('id="mkt-price-max"'), "expected Своя price toggle to reveal numeric От/До inputs");
    env5.emitDoc("input", { target: { id: "mkt-price-min", value: "9a00", dataset: {} } });
    env5.emitDoc("input", { target: { id: "mkt-price-max", value: "1200", dataset: {} } });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("modal-root").innerHTML, "от 900 до 1 200 ₽/ч") && hasNum(env5.elements.get("main").innerHTML, "от 900 до 1 200 ₽/ч"), "expected digits-only custom price range 900-1200 to filter catalog live");
    clickAction(env5, { a: "mkt-reset" });
    clickAction(env5, { a: "filter-close" });
    await flushMicrotasks(2);
    assert(!env5.elements.get("modal-root").innerHTML.trim(), "expected filter sheet closed");

    clickAction(env5, { a: "go", v: "brandbook" });
    await flushMicrotasks(4);
    const bbHtml = env5.elements.get("main").innerHTML;
    assert(bbHtml.includes('id="brandbook-page"') && bbHtml.includes('data-bb-pane="light"') && bbHtml.includes('data-bb-pane="dark"') && bbHtml.includes("Синий фон") && bbHtml.includes("hh-price-old") && bbHtml.includes("Inter") && bbHtml.includes("#F97316") && bbHtml.includes('id="bb-buttons"') && bbHtml.includes('id="bb-bounds"') && bbHtml.includes("bb-phone-frame"), "expected brandbook with white/dark/blue surfaces, orange notifications #F97316, full button/heart/icon catalog, spacing boundaries and mobile 390px frame");
    assert(bbHtml.includes('id="bb-logo"') && bbHtml.includes('data-surface="light"') && bbHtml.includes('data-surface="dark"') && bbHtml.includes('data-surface="blue"') && bbHtml.includes('class="brand-wordmark"') && !bbHtml.includes("M5.5 15Q15") && bbHtml.includes('id="bb-forms"') && bbHtml.includes('id="bb-cards-sys"') && bbHtml.includes('id="bb-study-states"') && bbHtml.includes('id="bb-dodont"') && bbHtml.includes("bb-input-error") && bbHtml.includes("plan-card featured super") && bbHtml.includes("bb-skel-bar") && bbHtml.includes('data-a="bb-copy-token"'), "expected extended brandbook sections: 3-surface circular Sakha logo + custom vector wordmark, forms/errors, tariffs/modals/toasts, study/skeleton/empty/danger states, Do/Dont, and copyable tokens");
    assert(bbHtml.includes('id="bb-sliders"') && bbHtml.includes('id="bb-hour-range-clean"') && bbHtml.includes('id="bb-hour-range-ticks"') && bbHtml.includes('id="bb-hour-range-ruler"') && bbHtml.includes('id="bb-layers"') && bbHtml.includes('id="bb-cabinet"') && bbHtml.includes('data-target="bb-cabinet"') && bbHtml.includes('id="bb-responsive"') && bbHtml.includes('id="bb-vp-slider"') && bbHtml.includes("bb-blueprint-grid") && bbHtml.includes('data-a="bb-day" data-v="sat"') && !bbHtml.includes('id="bb-motion"') && !bbHtml.includes("Нажми «Предложить» для перехода") && !bbHtml.includes("5%:") && bbHtml.includes("sakha-divider is-gold-logo") && bbHtml.includes("is-no-photo") && bbHtml.includes("hh-step-readout is-inline") && bbHtml.includes("tc-autobump-card") && bbHtml.includes("tc-wa-cfg") && bbHtml.includes("bb-bal-toggle") && bbHtml.includes("wallet-bar") && bbHtml.includes("tc-cal-hours") && bbHtml.includes("tc-bar-chart") && bbHtml.includes("tc-hh-meter") && bbHtml.includes("tc-score-track") && !bbHtml.includes("Справочник") && bbHtml.includes("Курсы") && !globalThis.EGE.kit.aiErrorBoxesHTML, "expected 3 brandbook sliders, interactive cabinet/balance/schedule/chart/score showcase, 5-tab phone nav without Справочник, nav link to bb-cabinet, and removed aiErrorBoxesHTML");
    clickAction(env5, { a: "bb-bal-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("0 ₽ · до старта") && env5.elements.get("main").innerHTML.includes("Нужен старт 5 000 ₽"), "expected bb-bal-toggle to switch brandbook balance preview to 0 ₽ blocked state");
    clickAction(env5, { a: "bb-bal-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("5 000 ₽ · активен") && env5.elements.get("main").innerHTML.includes("Пробный урок 0 ₽"), "expected second bb-bal-toggle to restore funded 5 000 ₽ active state");
    const bbChartsHtml = env5.elements.get("main").innerHTML;
    assert(
      bbChartsHtml.includes('id="bb-charts"') &&
      bbChartsHtml.includes("tc-bar-chart is-sticks") &&
      bbChartsHtml.includes("tc-bar-chart is-lollipop") &&
      bbChartsHtml.includes("tc-bar-chart is-capsule") &&
      bbChartsHtml.includes("tc-bar-chart is-dual") &&
      bbChartsHtml.includes("tc-bar-chart is-range") &&
      bbChartsHtml.includes("tc-bar-chart is-combo") &&
      !bbChartsHtml.includes("tc-bar-chart is-segmented") &&
      !bbChartsHtml.includes("bb-spark-sticks") &&
      bbChartsHtml.includes('id="bb-data-viz"') &&
      bbChartsHtml.includes("bb-line-chart") &&
      bbChartsHtml.includes("bb-donut-chart") &&
      bbChartsHtml.includes("bb-data-table") &&
      bbChartsHtml.includes("bb-tbl-search") &&
      bbChartsHtml.includes("3 колонки") &&
      bbChartsHtml.includes("5 колонок") &&
      bbChartsHtml.includes("7 колонок") &&
      !bbChartsHtml.includes("5 колонки") &&
      !bbChartsHtml.includes("7 колонки") &&
      bbChartsHtml.includes("tc-bar-min") &&
      bbChartsHtml.includes("review-price-row") &&
      bbChartsHtml.includes("08 · Мои ученики") &&
      bbChartsHtml.includes("09 · Шкала ИИ-проверки") &&
      bbChartsHtml.includes("https://wa.me/") &&
      bbChartsHtml.includes("https://t.me/") &&
      bbChartsHtml.includes("https://max.ru/"),
      "expected 6 stick-chart variants with combo trend, line+donut+table data-viz section, and WhatsApp/Telegram/MAX links"
    );
    clickAction(env5, { a: "bb-line-pt", idx: "5" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="bb-line-tick is-active" data-a="bb-line-pt" data-idx="5"'), "expected bb-line-pt=5 to activate line chart node");
    clickAction(env5, { a: "bb-donut-ds", v: "subjects" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("84.5к ₽"), "expected bb-donut-ds=subjects to switch donut dataset");
    clickAction(env5, { a: "bb-donut-slice", idx: "1" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('<b class="num">29%</b>'), "expected bb-donut-slice=1 to update donut center readout");
    clickAction(env5, { a: "bb-tbl-cols", cols: "3" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("bb-data-table cols-3") && env5.elements.get("main").innerHTML.includes("<th>Ученик и предмет</th>"), "expected bb-tbl-cols=3 to render 3-column table");
    clickAction(env5, { a: "bb-tbl-cols", cols: "7" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("bb-data-table cols-7") && env5.elements.get("main").innerHTML.includes("<th>На руки (94%)</th>"), "expected bb-tbl-cols=7 to render 7-column table");
    clickAction(env5, { a: "bb-tbl-filter", v: "chem" });
    await flushMicrotasks(2);
    const bbTblChemFull = env5.elements.get("main").innerHTML;
    const bbTblChemStart = bbTblChemFull.indexOf('id="bb-data-viz"');
    const bbTblChemEnd = bbTblChemFull.indexOf('id="bb-arch-split"');
    const bbTblChem = bbTblChemStart >= 0 ? bbTblChemFull.slice(bbTblChemStart, bbTblChemEnd > bbTblChemStart ? bbTblChemEnd : undefined) : bbTblChemFull;
    assert(bbTblChem.includes("Дамир Осипов") && !bbTblChem.includes("Мария Фёдорова"), "expected bb-tbl-filter=chem to filter table rows");
    clickAction(env5, { a: "bb-tbl-filter", v: "all" });
    clickAction(env5, { a: "bb-tbl-cols", cols: "5" });
    clickAction(env5, { a: "bb-donut-ds", v: "channels" });
    clickAction(env5, { a: "bb-line-pt", idx: "3" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "bb-chart-style", v: "lollipop" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="chip-btn on" data-a="bb-chart-style" data-v="lollipop"') && env5.elements.get("main").innerHTML.includes('class="bb-chart-card is-picked"'), "expected bb-chart-style=lollipop to highlight lollipop chip and card");
    clickAction(env5, { a: "bb-chart-data", v: "scores" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("диагностика 48") || env5.elements.get("main").innerHTML.includes("пробник ФИПИ 71"), "expected bb-chart-data=scores to switch chart dataset to exam scores");
    clickAction(env5, { a: "bb-chart-bar", idx: "0" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Сентябрь · диагностика 48"), "expected bb-chart-bar=0 to update active bar readout");
    clickAction(env5, { a: "bb-chart-data", v: "income" });
    clickAction(env5, { a: "bb-chart-bar", idx: "3" });
    clickAction(env5, { a: "bb-chart-style", v: "sticks" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "bb-copy-token", copy: "#0070FF · --accent" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").textContent.includes("#0070FF"), "expected token copy toast in brandbook");
    clickAction(env5, { a: "bb-plan-pick", v: "trial5k" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('plan-card featured picked'), "expected picking tariff in brandbook preview");
    clickAction(env5, { a: "bb-modal-open" });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="bb-modal-title"'), "expected sample brandbook modal to open");
    clickAction(env5, { a: "bb-modal-close" });
    await flushMicrotasks(2);
    assert(!env5.elements.get("modal-root").innerHTML.trim(), "expected sample brandbook modal to close");
    const iconMatches = bbHtml.match(/data-a="bb-icon-play"/g) || [];
    assert(iconMatches.length === 40 && bbHtml.includes('data-icon="wallet"') && bbHtml.includes('data-icon="shield"') && bbHtml.includes('data-icon="send"') && bbHtml.includes('data-icon="ohyorCross"') && bbHtml.includes('data-icon="sakhaStar"') && bbHtml.includes('data-icon="sakhaLattice"') && bbHtml.includes('data-icon="sakhaKun"') && !bbHtml.includes('data-icon="sakha"') && !bbHtml.includes('data-icon="aurora"') && bbHtml.includes('data-a="bb-icons-wave"'), "expected 40-icon catalog with Photo 2/3 Yakut ornaments and Photo 4 icons removed");
    assert(bbHtml.includes('id="bb-catalog"') && bbHtml.includes('id="bb-catalog-q"') && bbHtml.includes('id="bb-hero-banner"') && bbHtml.includes('id="bb-yakutia"') && bbHtml.includes('id="bb-landing-kit"') && bbHtml.includes('hero-tutor-student.jpg') && bbHtml.includes('hero-book-pages.jpg') && bbHtml.includes('hero-ai-models.jpg') && bbHtml.includes('hero-float-drift') && !bbHtml.includes('−30% к рынку') && !bbHtml.includes('/assets/iphone-motion.jpg') && !bbHtml.includes('hero-iphone-bezel') && !bbHtml.includes('hero-banner-form') && !bbHtml.includes('hero-banner-badges') && !bbHtml.includes('id="bb-hero-demo-q"') && !bbHtml.includes('land-search-strip') && bbHtml.includes('hero-banner-ctas') && bbHtml.includes('Открыть ИИ-модели') && !bbHtml.includes('hero-cta-secondary') && bbHtml.includes("sakha-medallion-btn") && bbHtml.includes("sakha-diamond-btn") && bbHtml.includes("btn sakha-pattern") && bbHtml.includes("sakha-divider"), "expected searchable brandbook catalog + Gemini Hero with 4 pure moving cards + Yakut ornament buttons + landing kit");
    clickAction(env5, { a: "bb-cat", v: "hero" });
    await flushMicrotasks(2);
    const bbFilteredHero = env5.elements.get("main").innerHTML;
    assert(bbFilteredHero.includes('id="bb-hero-banner"') && !bbFilteredHero.includes('id="bb-sliders"'), "expected bb-cat=hero filter to narrow brandbook down to hero components");
    clickAction(env5, { a: "bb-hero-primary" });
    await flushMicrotasks(2);
    const bbHeroClicked = env5.elements.get("main").innerHTML;
    assert(bbHeroClicked.includes("hero-cta-primary is-confirmed"), "expected gold hero CTA button in brandbook to toggle confirmed status");
    clickAction(env5, { a: "bb-cat-clear" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('id="bb-sliders"'), "expected bb-cat-clear to restore all brandbook sections");
    clickAction(env5, { a: "bb-icon-play", icon: "bell", label: "Уведомление (оранж.)", animDesc: "Звон" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('bb-icon-tile is-active is-anim') && env5.elements.get("main").innerHTML.includes("Уведомление (оранж.) · Звон"), "expected clicking an icon tile to activate its animation and update status readout");
    clickAction(env5, { a: "bb-icons-wave" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "bb-day", v: "sat" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="day-cir on" data-a="bb-day" data-v="sat"') && env5.elements.get("main").innerHTML.includes('data-bb="day-label">Сб 14'), "expected clicking Сб 14 in brandbook to activate Saturday and update mobile day readout");
    clickAction(env5, { a: "bb-vp", w: "320" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("max-width:320px") && env5.elements.get("main").innerHTML.includes("Mini · 1 кол. узкая"), "expected bb-vp=320 to resize responsive container sandbox and update mode badge");
    clickAction(env5, { a: "bb-vp", w: "768" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("max-width:768px") && env5.elements.get("main").innerHTML.includes("Tablet · 2 кол."), "expected bb-vp=768 to switch responsive container sandbox to Tablet mode");
    clickAction(env5, { a: "bb-slider-style", v: "ruler" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("hh-time-range is-ruler"), "expected selecting ruler slider variant to apply is-ruler style across previews");
    clickAction(env5, { a: "bb-preset", price: "2400" });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("main").innerHTML, "2 400 ₽") && env5.elements.get("main").innerHTML.includes("выше рынка") && env5.elements.get("main").innerHTML.includes("diff-tag pro"), "expected above-market preset 2 400 ₽ to display purple high-qualification tags");
    clickAction(env5, { a: "bb-bid" });
    await flushMicrotasks(2);
    const bbAfterBid = env5.elements.get("main").innerHTML;
    const bbSideToast = env5.elements.get("toast");
    assert(bbAfterBid.includes("is-confirmed") && bbAfterBid.includes("✓ Подтверждено") && bbAfterBid.includes("Предложение передано преподавателю") && bbAfterBid.includes("chip notif") && !bbAfterBid.includes("переход выполнен"), "expected brandbook Подтвердить CTA to transition into green Подтверждено with orange Brandbook notification below");
    assert(bbSideToast.className === "toast is-side" && bbSideToast.innerHTML.includes("Предложение передано преподавателю") && !bbSideToast.innerHTML.includes("WhatsApp"), "expected brandbook Подтвердить CTA to trigger side notification without literal WhatsApp text");
    clickAction(env5, { a: "bb-bounds-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("hide-guides"), "expected bounds toggle to switch blueprint guide visibility");
    clickAction(env5, { a: "bb-fav" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('aria-pressed="false"'), "expected brandbook heart favorite toggle");
    clickAction(env5, { a: "bb-step", step: "-50" });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("main").innerHTML, "2 350 ₽"), "expected brandbook price stepper from 2400 to 2350");
    clickAction(env5, { a: "bb-mode", v: "dark" });
    await flushMicrotasks(2);
    const bbDarkOnly = env5.elements.get("main").innerHTML;
    assert(!bbDarkOnly.includes('data-bb-pane="light"') && bbDarkOnly.includes('data-bb-pane="dark"'), "expected brandbook dark-only mode toggle");

    clickAction(env5, { a: "go", v: "fees" });
    await flushMicrotasks(4);
    const feesHtml = env5.elements.get("main").innerHTML;
    assert(
      feesHtml.includes('id="fees-page"') &&
      feesHtml.includes("СБП") &&
      feesHtml.includes("Карта РФ") &&
      feesHtml.includes("5%") &&
      feesHtml.includes("1%") &&
      feesHtml.includes("490 ₽") &&
      !feesHtml.includes("1 490") &&
      !feesHtml.includes("PRO") &&
      feesHtml.includes("Без платных подписок и скрытых доплат") &&
      hasNum(feesHtml, "752 ₽") &&
      feesHtml.includes("40 ₽") &&
      feesHtml.includes("8 ₽") &&
      feesHtml.includes('href="/refunds"') &&
      feesHtml.includes('href="/terms"') &&
      feesHtml.includes("land-footer") &&
      !feesHtml.includes("Открыть Брендбук"),
      "expected updated /fees page with SBP 0% / Card +3%, 5% / 1% fees, 490 ₽ start, no PRO tariff wording, 752/40/8 default calc, legal links, and footer without internal brandbook button"
    );
    clickAction(env5, { a: "fees-rate", rate: "2000" });
    await flushMicrotasks(2);
    const feesUpdated = env5.elements.get("main").innerHTML;
    assert(hasNum(feesUpdated, "1 880 ₽") && feesUpdated.includes("100 ₽") && feesUpdated.includes("20 ₽"), "expected /fees calculator preset to recalculate 94%/5%+1% split for 2000");
    clickAction(env5, { a: "fees-source", v: "own" });
    await flushMicrotasks(2);
    const feesOwn = env5.elements.get("main").innerHTML;
    assert(hasNum(feesOwn, "1 960 ₽") && feesOwn.includes("20 ₽"), "expected /fees calculator source toggle to recalculate 98%/1%+1% split for own students");
    clickAction(env5, { a: "fees-method", v: "card" });
    await flushMicrotasks(2);
    const feesCard = env5.elements.get("main").innerHTML;
    assert(hasNum(feesCard, "2 060 ₽"), "expected /fees calculator method toggle to add +3% card fee for 2000 ₽");

    clickAction(env5, { a: "go", v: "brandbook" });
    await flushMicrotasks(4);
    const bbHtmlCheck = env5.elements.get("main").innerHTML;
    assert(bbHtmlCheck.includes("bb-subj-toggle"), "expected custom hh-select dropdown trigger in brandbook");
    assert(bbHtmlCheck.includes("card plan-card"), "expected tariff cards to include .card base class");
    assert(bbHtmlCheck.includes("bb-preview-toast-close"), "expected close button on brandbook side toast preview");
    assert(bbHtmlCheck.includes("bb-cancel-demo"), "expected adaptive cancel demo button");

    clickAction(env5, { a: "bb-subj-toggle" });
    await flushMicrotasks(2);
    const openMenuHtml = env5.elements.get("main").innerHTML;
    assert(openMenuHtml.includes('role="listbox"') && openMenuHtml.includes("bb-subj-pick"), "expected custom subject dropdown menu to open");
    clickAction(env5, { a: "bb-subj-pick", v: "chem" });
    await flushMicrotasks(2);
    const pickedSubjHtml = env5.elements.get("main").innerHTML;
    assert(pickedSubjHtml.includes("Химия · ЕГЭ 2027") && !pickedSubjHtml.includes('role="listbox"'), "expected picked subject and closed menu");

    clickAction(env5, { a: "bb-cancel-demo" });
    await flushMicrotasks(2);
    const cancelHtml = env5.elements.get("main").innerHTML;
    assert(cancelHtml.includes("is-undone") && cancelHtml.includes("Запись отменена · вернуть"), "expected adaptive undone state on cancel button");
    const liveSideToast = env5.elements.get("toast");
    assert(liveSideToast && liveSideToast.className === "toast is-side" && liveSideToast.innerHTML.includes('data-a="toast-close"'), "expected live side toast with close button");
    clickAction(env5, { a: "toast-close" });
    assert(liveSideToast.hidden === true || (liveSideToast.className && liveSideToast.className.includes("is-dismissing")), "expected toast-close to hide or dismiss side toast");

    clickAction(env5, { a: "bb-preview-toast-close" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("bb-preview-toast-reset"), "expected dismissed preview toast restore button");
    clickAction(env5, { a: "bb-preview-toast-reset" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("bb-preview-toast-close"), "expected restored preview toast close button");

    clickAction(env5, { a: "bb-sakha-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("✓ Сөп · Ставка отправлена"), "expected Sakha Ohyor pattern button in brandbook to transition to confirmed state");
    const sakhaBbToast = env5.elements.get("toast");
    assert(sakhaBbToast && sakhaBbToast.className === "toast is-side" && sakhaBbToast.innerHTML.includes("Сөп · Ставка отправлена"), "expected Sakha toggle in brandbook to show side toast");
    clickAction(env5, { a: "bb-sakha-medallion" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="sakha-medallion-btn is-confirmed"'), "expected Kun Ohyor medallion in brandbook to transition to confirmed state");
    clickAction(env5, { a: "bb-sakha-diamond" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="sakha-diamond-btn is-confirmed"'), "expected Sulus diamond in brandbook to transition to confirmed state");
    clickAction(env5, { a: "bb-faq-toggle", i: "1" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="bb-faq-toggle" data-i="1" aria-expanded="true"'), "expected FAQ item in brandbook landing catalog to expand on click");

    clickAction(env5, { a: "bb-mode", v: "both" });
    await flushMicrotasks(2);
    const bbV2Html = env5.elements.get("main").innerHTML;
    const catTargetIds = globalThis.EGE.kit.CATALOG_ITEMS.map((it) => it.targetId);
    assert(
      globalThis.EGE.kit.CATALOG_ITEMS.length === 27 &&
      ["bb-market-app", "bb-cabinet", "bb-data-viz", "bb-mask-trainer", "bb-payments", "bb-ui-kit-shells", "bb-telemetry-etl", "bb-admin-kit", "bb-arch-split", "bb-ege-timers", "bb-a11y", "bb-layers", "bb-bounds", "bb-dodont", "bb-compare"].every((id) => catTargetIds.includes(id)),
      "expected 27 catalog items covering all brandbook sections including admin-kit, arch-split, mask-trainer, payments, ui-kit-shells, telemetry-etl, ege-timers, a11y, /market, cabinet/balance, data-viz, layers, bounds, dodont, and compare"
    );
    assert(
      !bbV2Html.includes("Unbounded") &&
      bbV2Html.includes("Inter + IBM Plex Mono") &&
      bbV2Html.includes('id="bb-toc"') &&
      bbV2Html.includes("bb-logo-donts") &&
      bbV2Html.includes("bb-wcag-grid") &&
      bbV2Html.includes("#C59B5F") &&
      bbV2Html.includes("bb-tabbar-mock") &&
      bbV2Html.includes("Как ученик") &&
      bbV2Html.includes("Как преподаватель") &&
      bbV2Html.includes("savings-bar-fill gold-fill") &&
      bbV2Html.includes("bb-elev-grid") &&
      bbV2Html.includes('id="bb-market-app"') &&
      bbV2Html.includes("bb-tone-grid") &&
      bbV2Html.includes("Шкала слоёв интерфейса (z-index)"),
      "expected updated brandbook sections: Gold #C59B5F, 5-tab mobile bar, role selector, Inter + IBM Plex Mono, quick TOC, logo don'ts, WCAG contrast grid, elevation grid, /market anatomy, Tone of Voice, and z-index table"
    );

    const directSvg = globalThis.EGE.ui.brandLogoSVG("blue", "lockup");
    const directMarkSvg = globalThis.EGE.ui.brandLogoSVG("dark", "mark");
    const directLightMarkSvg = globalThis.EGE.ui.brandLogoSVG("light", "mark");
    const starPath = globalThis.EGE.ui.VEKTOR_STAR_D || "";
    assert(
      directSvg.startsWith("<svg ") && directSvg.includes('xmlns="http://www.w3.org/2000/svg"') && directSvg.includes('viewBox="0 0 260 72"') && directSvg.includes('fill="#0070ff"') && directSvg.includes("<path d=") &&
      directMarkSvg.startsWith("<svg ") && directMarkSvg.includes('viewBox="0 0 64 64"') && directMarkSvg.includes('fill="#0b0d12"') &&
      directMarkSvg.includes("#4285f4") && directMarkSvg.includes("#ea4335") && directMarkSvg.includes("#fbbc04") && directMarkSvg.includes("#34a853") &&
      directLightMarkSvg.includes("#4285f4") && directLightMarkSvg.includes("#ea4335") &&
      starPath.startsWith("M32.00 4.40") && starPath.endsWith("Z") &&
      bbV2Html.includes("logo-photo1-dark.svg") &&
      bbV2Html.includes("logo-photo2-light.svg") &&
      bbV2Html.includes("logo-animated.svg"),
      "expected brandLogoSVG & #bb-logo to emit 6-point Gemini multi-color star logo on dark/light, white on blue, and showcase SVG files"
    );
    const p1200 = (1200).toLocaleString("ru-RU");
    const homeSubHtml = globalThis.EGE.views.brandbook.viewBrandbook(
      { inside: false },
      { dark: false, ui: { role: "student", brandbook: { subsite: "home" } } }
    );
    assert(
      homeSubHtml.includes("−50 ₽") &&
      homeSubHtml.includes("+50 ₽") &&
      homeSubHtml.includes(p1200 + " ₽/ч") &&
      homeSubHtml.includes("Сөп · Предложить " + p1200 + " ₽") &&
      !homeSubHtml.includes(">−50<") &&
      !homeSubHtml.includes(">+50<"),
      "expected canonical −50 ₽ / +50 ₽ / 1 200 ₽/ч / Сөп · Предложить 1 200 ₽ in home subsite"
    );
    clickAction(env5, { a: "bb-logo-dl", surface: "blue", kind: "lockup" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").innerHTML.includes("Экспорт SVG"), "expected bb-logo-dl to trigger SVG export side toast");
    clickAction(env5, { a: "bb-logo-copy", surface: "dark", kind: "mark" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").innerHTML.includes("SVG в буфере"), "expected bb-logo-copy to store dark mark SVG and notify");

    clickAction(env5, { a: "bb-export-tokens", fmt: "css" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").innerHTML.includes("Экспорт :root CSS"), "expected bb-export-tokens css notification");
    clickAction(env5, { a: "bb-export-tokens", fmt: "json" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").innerHTML.includes("Экспорт tokens.json"), "expected bb-export-tokens json notification");

    clickAction(env5, { a: "bb-market-req-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Преподаватель подтвердил") && env5.elements.get("main").innerHTML.includes("Написать"), "expected bb-market-req-toggle to switch demo request into confirmed state with chat action");
    clickAction(env5, { a: "bb-app-role", role: "tutor" });
    await flushMicrotasks(2);
    const bbTutorAppHtml = env5.elements.get("main").innerHTML;
    assert(bbTutorAppHtml.includes("tc-req-card") && bbTutorAppHtml.includes("Поднять анкету (раз в 4 ч)") && bbTutorAppHtml.includes("на руки 94%") && bbTutorAppHtml.includes("Календарь учеников") && bbTutorAppHtml.includes("Ученики ищут") && bbTutorAppHtml.includes("side-badge-jump"), "expected bb-app-role=tutor in brandbook to display Tutor Cabinet card with 4h bump button, 7-item teacher sidebar with jump badge, and 94% payout");
    clickAction(env5, { a: "bb-app-role", role: "student" });
    await flushMicrotasks(2);

    clickAction(env5, { a: "bb-reduced-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('class="land-page is-reduced"') && env5.elements.get("main").innerHTML.includes("Reduced Motion: ВКЛ ✓"), "expected bb-reduced-toggle to apply .is-reduced class to brandbook page");
    clickAction(env5, { a: "bb-reduced-toggle" });
    await flushMicrotasks(2);
    assert(!env5.elements.get("main").innerHTML.includes("is-reduced"), "expected second bb-reduced-toggle click to restore normal motion");

    clickAction(env5, { a: "bb-mode", v: "dark" });
    await flushMicrotasks(2);
    const bbDarkSynced = env5.elements.get("main").innerHTML;
    const surfSlice = bbDarkSynced.slice(bbDarkSynced.indexOf('id="bb-surfaces"'), bbDarkSynced.indexOf('id="bb-fonts"'));
    const yakSlice = bbDarkSynced.slice(bbDarkSynced.indexOf('id="bb-yakutia"'), bbDarkSynced.indexOf('id="bb-buttons"'));
    assert(!surfSlice.includes("cols-3") && surfSlice.includes('class="bb-pane is-dark"') && !yakSlice.includes('class="bb-cols"'), "expected bb-mode=dark to sync #bb-surfaces and #bb-yakutia to dark-only panes");
    clickAction(env5, { a: "bb-mode", v: "both" });
    await flushMicrotasks(2);

    clickAction(env5, { a: "go", v: "landing" });
    await flushMicrotasks(2);
    const landFullHtml = env5.elements.get("main").innerHTML;
    assert(landFullHtml.includes('class="land-hero-banner is-gemini-hero"') && landFullHtml.includes("Открыть ИИ-модели") && landFullHtml.includes("hero-cta-primary") && landFullHtml.includes("hero-float-card") && !landFullHtml.includes("hero-cta-secondary") && !landFullHtml.includes("hero-banner-form"), "expected hero banner Gemini CTA + float cards without top search form or secondary CTA");
    assert(!landFullHtml.includes("land-search-strip") && !landFullHtml.includes("hh-blue-banner") && !landFullHtml.includes("hero-iphone-bezel") && landFullHtml.includes("/assets/hero-tutor-student.jpg") && landFullHtml.includes("/assets/hero-book-pages.jpg") && landFullHtml.includes("/assets/hero-ai-models.jpg") && landFullHtml.includes("hero-float-drift") && !landFullHtml.includes("−30% к рынку"), "expected Gemini Hero 4 pure moving cards without overlays or search strip");
    assert(landFullHtml.includes('class="land-plain-line"') && !landFullHtml.includes("sakha-gold-emblem") && landFullHtml.includes('class="land-footer is-minimal small muted"') && landFullHtml.includes("land-mobile-sticky"), "expected plain bottom line, no gold emblem, minimal 4-link footer, and sticky mobile CTA");
    assert(
      !landFullHtml.includes("Комиссия 5%") && !landFullHtml.includes("752 ₽") &&
      !landFullHtml.includes("wa-btn") && !landFullHtml.includes("bid-stepper"),
      "expected landing to keep 5% commission split and legacy wa-btn/bid-stepper classes off /landing"
    );

    clickAction(env5, { a: "coop-open" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("modal-root").innerHTML.includes('id="coop-modal-title"') &&
      env5.elements.get("modal-root").innerHTML.includes("sheet-grabber") &&
      !env5.elements.get("modal-root").innerHTML.includes('aria-label="Закрыть"'),
      "expected coop-open to render grabber cooperation modal without close cross"
    );
    clickAction(env5, { a: "coop-to-apply" });
    await flushMicrotasks(2);
    assert(env5.elements.get("modal-root").innerHTML.includes('id="ta-modal-title"'), "expected coop-to-apply to transition into tutor application modal");
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    clickAction(env5, { a: "tutor-apply-step", step: "50" });
    await flushMicrotasks(2);
    assert(hasNum(env5.elements.get("modal-root").innerHTML, "1 400 ₽/ч") && env5.elements.get("modal-root").innerHTML.includes("Выше рынка · Профи"), "expected tutor apply stepper to reach 1 400 ₽/ч with Pro qualification hint");
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tutor-apply" } }) }, preventDefault() {} });
    assert(env5.elements.get("modal-root").innerHTML.includes("Укажи имя и фамилию преподавателя."), "expected validation error when submitting empty tutor application");
    env5.elements.set("ta-name", { value: "Анна Соколова" });
    env5.elements.set("ta-subj", { value: "bio" });
    env5.elements.set("ta-contact", { value: "t.me/anna_bio" });
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tutor-apply" } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    assert(!env5.elements.get("modal-root").innerHTML.trim(), "expected tutor apply modal closed after valid submit");
    const tutorSideToast = env5.elements.get("toast");
    assert(tutorSideToast && tutorSideToast.className === "toast is-side" && tutorSideToast.innerHTML.includes("Анкета принята на проверку"), "expected side notification after submitting tutor application");

    clickAction(env5, { a: "book-open", id: globalThis.EGE.tutors.LIST[0].id, hour: "14:00" });
    await flushMicrotasks(2);
    const modalBookHtml = env5.elements.get("modal-root").innerHTML;
    assert(modalBookHtml.includes('id="bid-submit-btn"') && modalBookHtml.includes("bid-submit-main") && modalBookHtml.includes("Предложить ") && !modalBookHtml.includes("sakha-pattern") && !modalBookHtml.includes("Сөп · Предложить"), "expected booking modal to use clean plain Предложить CTA button centered in footer");
    assert(
      env5.elements.get("main").innerHTML.includes('id="land-market"') &&
      !env5.elements.get("main").innerHTML.includes('data-a="mkt-exam"') &&
      env5.elements.get("main").innerHTML.includes('data-a="filter-open"') &&
      !env5.elements.get("main").innerHTML.includes("Поиск репетитора"),
      "expected book-open while already authenticated on landing to transition into student Поиск cabinet"
    );
    clickAction(env5, { a: "book-close" });
    await flushMicrotasks(2);
    assert(!env5.elements.get("main").innerHTML.includes("wa-btn") && !env5.elements.get("main").innerHTML.includes("bid-stepper"), "expected zero legacy wa-btn or bid-stepper classes remaining in rendered cabinet HTML");

    clickAction(env5, { a: "mkt-reset" });
    await flushMicrotasks(2);

    // 8. Проверка выбора роли при входе (по умолчанию — ученик), 5-вкладочного .tabbar и личного кабинета преподавателя
    clickAction(env5, { a: "auth-modal-open" });
    await flushMicrotasks(3);
    const authModalDefault = env5.elements.get("modal-root").innerHTML;
    assert(
      authModalDefault.includes("auth-modal-shell") &&
      authModalDefault.includes("is-auth-sheet") &&
      authModalDefault.includes("sheet-grabber") &&
      !authModalDefault.includes('data-a="auth-tab"') &&
      authModalDefault.includes('class="auth-actions-row"') &&
      !authModalDefault.includes('data-a="auth-role"') &&
      !authModalDefault.includes('data-a="auth-guest"') &&
      !authModalDefault.includes("Впервые на платформе?"),
      "expected unified auth modal without mode tabs, role selector, demo button, or footer switcher"
    );
    clickAction(env5, { a: "auth-modal-close" });
    clickAction(env5, { a: "go", v: "home" });
    clickAction(env5, { a: "comm-tab", tab: "chats" });
    await flushMicrotasks(6);
    const studentSideHtml = env5.elements.get("side-nav").innerHTML;
    const studentTabHtml = env5.elements.get("tabbar").innerHTML;
    const studentMainHtml = env5.elements.get("main").innerHTML;
    assert(
      !studentSideHtml.includes("Профиль") && !studentTabHtml.includes("Профиль") &&
      !studentSideHtml.includes("Учёба") && !studentTabHtml.includes("Учёба") &&
      !studentSideHtml.includes('data-v="tests"') && !studentTabHtml.includes('data-v="tests"') &&
      !studentSideHtml.includes('data-v="teacher-agent"') &&
      studentSideHtml.includes("Календарь") && studentSideHtml.includes("Общение") && studentSideHtml.includes("Ещё") &&
      studentTabHtml.includes("Общение") && studentTabHtml.includes("ИИ") && studentTabHtml.includes("Поиск") && studentTabHtml.includes("Курсы") && studentTabHtml.includes("Календарь") &&
      env5.elements.get("side-foot").innerHTML.includes('id="side-profile-btn"') &&
      env5.elements.get("top-profile").dataset.v === "profile",
      "expected unified desktop nav (Календарь, Общение, Ещё) + 5-tab mobile nav without Учёба and footer/topbar Profile triggers for student"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("side-nav").innerHTML.includes('data-v="market"') &&
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-courses"'),
      "expected Поиск and Курсы inside expanded student desktop Ещё group"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("tutor-balance-dock").hidden === true && env5.elements.get("tutor-balance-dock").innerHTML === "", "expected teacher floating balance dock hidden in student mode");
    assert(
      !studentMainHtml.includes("comm-head-seg") &&
      studentMainHtml.includes('id="tc-tg-shell"') &&
      studentMainHtml.includes("tc-tg-rail") &&
      studentMainHtml.includes('data-tab="chats"') &&
      studentMainHtml.includes('data-tab="bids"') &&
      studentMainHtml.includes('data-tab="fav"') &&
      studentMainHtml.includes('data-tab="unread"') &&
      studentMainHtml.includes("Все чаты") &&
      studentMainHtml.includes("Отклики") &&
      studentMainHtml.includes("Избранное") &&
      studentMainHtml.includes("Непрочитанные"),
      "expected demo student login to land on Общение with 4 Telegram folders (Все чаты, Отклики, Избранное, Непрочитанные)"
    );
    const activeThreadMatch = studentMainHtml.match(/data-a="mc-thread-fav-toggle"[^>]*data-thread-id="([^"]+)"/);
    if (activeThreadMatch) {
      clickAction(env5, { a: "mc-thread-fav-toggle", threadId: activeThreadMatch[1] });
      await flushMicrotasks(2);
      clickAction(env5, { a: "comm-tab", tab: "fav" });
      await flushMicrotasks(2);
      const favMainHtml = env5.elements.get("main").innerHTML;
      assert(favMainHtml.includes('id="tc-tg-shell"') && favMainHtml.includes(activeThreadMatch[1]), "expected favorited student thread to appear in Избранное folder");
      clickAction(env5, { a: "mc-thread-fav-toggle", threadId: activeThreadMatch[1] });
      await flushMicrotasks(2);
      assert(env5.elements.get("main").innerHTML.includes("Избранных диалогов нет"), "expected clicking mc-thread-fav-toggle inside Избранное to un-favorite and immediately re-render empty state");
    }
    clickAction(env5, { a: "comm-tab", tab: "bids" });
    await flushMicrotasks(2);
    const stuBidsHtml = env5.elements.get("main").innerHTML;
    assert(stuBidsHtml.includes("stu-tg-bids-pane"), "expected Отклики folder to render inside stu-tg-bids-pane");
    assert(!stuBidsHtml.includes("home-bid-seg") && !stuBidsHtml.includes('data-a="home-bid-filter"'), "expected Отклики folder not to render redundant filter bar");
    const bidsMktCssText = readFileText("frontend/styles/marketplace.css");
    assert(
      bidsMktCssText.includes(".tc-tg-shell:not(:has(.has-active-thread)):has(.comm-chat-sidebar) .stu-tg-bids-pane") &&
      bidsMktCssText.includes(".tc-tg-shell:not(:has(.has-active-thread)) .bids-side-head {\n    order: 1;"),
      "expected marketplace.css to unwrap .stu-tg-bids-pane via display: contents and order .bids-side-head first on mobile"
    );
    clickAction(env5, { a: "comm-tab", tab: "chats" });
    await flushMicrotasks(2);
    const stuAllChatsHtml = env5.elements.get("main").innerHTML;
    assert(
      stuAllChatsHtml.includes('data-thread-id="support:vektor"') &&
      stuAllChatsHtml.includes("Техподдержка") &&
      stuAllChatsHtml.includes("mc-support-star"),
      "expected student Все чаты folder to include pinned starred Техподдержка chat"
    );
    assert(!readFileText("frontend/index.html").includes('id="top-market"'), "expected top-market removed from mobile topbar");

    clickAction(env5, { a: "go", v: "study" });
    await flushMicrotasks(3);
    const studyDefaultHtml = env5.elements.get("main").innerHTML;
    assert(
      !studyDefaultHtml.includes('id="study-overview-cards"') &&
      !studyDefaultHtml.includes("Главный срок") &&
      !studyDefaultHtml.includes("Быстрый переход") &&
      (studyDefaultHtml.includes('id="study-week-strip"') || studyDefaultHtml.includes("Вы пока не записаны")),
      "expected study view default График tab to render calendar without Главный срок and Быстрый переход"
    );
    clickAction(env5, { a: "study-tab", tab: "tests" });
    await flushMicrotasks(3);
    assert(env5.elements.get("main").innerHTML.includes("Тесты ЕГЭ"), "expected Учёба -> Тесты ЕГЭ tab to render trainer hub");
    clickAction(env5, { a: "study-tab", tab: "stats" });
    await flushMicrotasks(3);
    assert(env5.elements.get("main").innerHTML.includes("Подготовка в цифрах"), "expected Учёба -> Показатели tab to render stats");

    clickAction(env5, { a: "brand-go-tutors" });
    await flushMicrotasks(4);
    const marketHtmlAfterLogo = env5.elements.get("main").innerHTML;
    assert(marketHtmlAfterLogo.includes('id="land-market"') && marketHtmlAfterLogo.includes('id="mkt-q"'), "expected clicking logo (brand-go-tutors) to navigate to student Поиск view");
    assert(
      marketHtmlAfterLogo.includes('id="mkt-quick-rail"') &&
      marketHtmlAfterLogo.includes("chip-rail swipe is-single-row") &&
      marketHtmlAfterLogo.includes('data-a="filter-open"') &&
      !marketHtmlAfterLogo.includes("+ Якутск") &&
      !marketHtmlAfterLogo.includes("+ Москва") &&
      !marketHtmlAfterLogo.includes("+ Английский ЕГЭ") &&
      !marketHtmlAfterLogo.includes("+ Ещё направления") &&
      !marketHtmlAfterLogo.includes("+ Русский"),
      "expected #mkt-quick-rail to render clean single-row bar with Фильтры trigger and zero + quick-chip clutter"
    );

    clickAction(env5, { a: "go", v: "profile" });
    await flushMicrotasks(3);
    const demoProfHtml = env5.elements.get("main").innerHTML;
    assert(
      !demoProfHtml.includes("Вход в аккаунт") &&
      !demoProfHtml.includes("Режим кабинета") &&
      !demoProfHtml.includes("Оформление") &&
      !demoProfHtml.includes("Личный профиль") &&
      !demoProfHtml.includes('<div class="eyebrow">Профиль</div>') &&
      !demoProfHtml.includes("Анкета ученика") &&
      !demoProfHtml.includes("Личные данные") &&
      !demoProfHtml.includes('id="pf-name"') &&
      !demoProfHtml.includes('id="pf-grade"') &&
      !demoProfHtml.includes('id="pf-city"') &&
      !demoProfHtml.includes('id="pf-phone"') &&
      !demoProfHtml.includes('id="pf-goal"') &&
      !demoProfHtml.includes('id="pf-account-edit-form"') &&
      demoProfHtml.includes("stu-hero-card") &&
      demoProfHtml.includes("stu-hero-top") &&
      demoProfHtml.includes("stu-hero-foot") &&
      demoProfHtml.includes("profile-setup-title-row") &&
      demoProfHtml.includes('id="pf-photo-file"') &&
      demoProfHtml.includes("Добавить фото") &&
      demoProfHtml.includes('data-a="pf-account-edit"') &&
      demoProfHtml.includes("Редактировать") &&
      demoProfHtml.includes("stu-hero-logout-btn") &&
      !demoProfHtml.includes("Целевые баллы") &&
      !demoProfHtml.includes("Предметы для подготовки") &&
      !demoProfHtml.includes("Сохранить профиль") &&
      demoProfHtml.includes('id="stu-linked-accounts"') &&
      !demoProfHtml.includes("Быстрый вход и уведомления") &&
      !demoProfHtml.includes("Привяжите Google или Telegram") &&
      !demoProfHtml.includes("Мгновенный вход, коды и уведомления") &&
      demoProfHtml.includes("Google") &&
      demoProfHtml.includes("stu-link-row") &&
      demoProfHtml.includes("Привязать Google") &&
      demoProfHtml.includes("Привязать Telegram") &&
      demoProfHtml.includes("stu-data-backup-row") &&
      demoProfHtml.includes('data-a="export"') &&
      demoProfHtml.includes('data-a="import"') &&
      demoProfHtml.includes("stu-data-reset-row") &&
      demoProfHtml.includes('data-a="reset-ask"') &&
      demoProfHtml.includes('data-a="auth-logout"'),
      "expected clean demo Student Profile hiding personal fields until Редактировать is clicked"
    );
    clickAction(env5, { a: "pf-account-edit" });
    await flushMicrotasks(2);
    const editProfHtml = env5.elements.get("main").innerHTML;
    assert(
      editProfHtml.includes('id="pf-account-edit-form"') &&
      editProfHtml.includes('id="pf-name"') &&
      editProfHtml.includes('<legend><label for="pf-name">Имя и фамилия</label></legend>') &&
      editProfHtml.includes('<fieldset class="stu-notch-field is-select">') &&
      editProfHtml.includes('id="pf-grade"') &&
      editProfHtml.includes('<legend>Класс или цель</legend>') &&
      editProfHtml.includes('id="pf-city"') &&
      editProfHtml.includes('data-a="pf-city-toggle"') &&
      editProfHtml.includes('<legend>Город</legend>') &&
      editProfHtml.includes('value="Якутск" selected') &&
      editProfHtml.includes("Автоматически меняем ваш часовой пояс к этому городу") &&
      editProfHtml.includes('<fieldset class="stu-notch-field is-phone">') &&
      editProfHtml.includes('id="pf-phone"') &&
      editProfHtml.includes('id="phone-field-pf-phone"') &&
      editProfHtml.includes('data-a="phone-country-toggle" data-scope="pf-phone"') &&
      editProfHtml.includes('<fieldset class="stu-notch-field is-textarea">') &&
      editProfHtml.includes('<legend><label for="pf-goal">') &&
      editProfHtml.includes('id="pf-goal"') &&
      editProfHtml.includes("Предметы для подготовки") &&
      editProfHtml.includes("Целевые баллы") &&
      editProfHtml.includes("Даты экзаменов"),
      "expected clicking Редактировать on Student Profile to open #pf-account-edit-form with compact notched personal and prep fields"
    );
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "pf-account-edit" },
          elements: {
            name: { value: "Анна Обновлённая" },
            city: { value: "Москва" },
            phone: { value: "+7 914 555 22 11" },
            telegram: { value: "@anna_upd" }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(2);
    const updatedAccHtml = env5.elements.get("main").innerHTML;
    assert(
      updatedAccHtml.includes("Анна Обновлённая") &&
      updatedAccHtml.includes("Москва") &&
      !updatedAccHtml.includes('id="pf-account-edit-form"'),
      "expected submitting #pf-account-edit-form to update Личный профиль hero and collapse form"
    );
    const baseCssText = readFileText("ux-ui/styles/base.css");
    const mktCssCheckText = readFileText("frontend/styles/marketplace.css");
    const indexHtmlText = readFileText("frontend/index.html");
    assert(
      baseCssText.includes("grid-template-rows: auto minmax(0, 1fr); align-content: start;") &&
      baseCssText.includes("--tb-sz: 42px;") &&
      baseCssText.includes(".mobile-drawer-btn") &&
      baseCssText.includes(".mob-drawer") &&
      baseCssText.includes("border-radius: 0 24px 24px 0;") &&
      baseCssText.includes(".top-ta-mode-seg") &&
      baseCssText.includes(".mob-drawer-search-box") &&
      /\.mob-drawer-search-box\s*\{[^}]*border-radius:\s*var\(--r-pill\);/.test(baseCssText) &&
      baseCssText.includes('body:not([data-site="admin"]) .tabbar') &&
      /body:not\(\[data-site="admin"\]\)\s+\.tabbar\s*\{[^}]*display:\s*none\s*!important;/.test(baseCssText) &&
      baseCssText.includes("border-top: 0;") &&
      mktCssCheckText.includes(".mc-lesson-acts {") &&
      mktCssCheckText.includes("flex-wrap: nowrap;") &&
      indexHtmlText.includes('id="top-profile"') &&
      indexHtmlText.includes('class="icon-btn top-profile-btn"') &&
      indexHtmlText.includes('id="mobile-drawer-open"') &&
      indexHtmlText.includes('id="top-ta-mode"') &&
      indexHtmlText.includes('id="mobile-drawer"') &&
      indexHtmlText.includes('id="mobile-drawer-backdrop"') &&
      baseCssText.includes('.topbar:has(#top-profile[aria-current="page"]) #top-balance-slot:not([hidden])') &&
      /\.topbar:has\(#top-profile\[aria-current="page"\]\)\s+#top-balance-slot\s+\.top-bal-wrap\s*\{[^}]*border-radius:\s*var\(--r-pill\);/.test(baseCssText),
      "expected mobile topbar grid row fix, --tb-sz: 42px sizing, rounded drawer corners, top-ta-mode pill switcher, borderless tabbar, profile balance pill & unified mobile drawer styles in base.css, single-row .mc-lesson-acts in marketplace.css, and avatar #top-profile + #top-ta-mode + mobile drawer nodes in index.html"
    );
    // Restore original demo city Якутск before region phone picker assertions
    clickAction(env5, { a: "pf-account-edit" });
    await flushMicrotasks(1);
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "pf-account-edit" },
          elements: {
            name: { value: "Алина" },
            city: { value: "Якутск" },
            phone: { value: "" },
            telegram: { value: "" }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(2);
    // Open #pf-account-edit-form to test region selector & auto '+7' formatting on #pf-phone
    clickAction(env5, { a: "pf-account-edit" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "phone-country-toggle", scope: "pf-phone" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes('class="cv-country-menu"') &&
      env5.elements.get("main").innerHTML.includes('data-a="phone-country-pick" data-scope="pf-phone"'),
      "expected phone-country-toggle to open region menu for #pf-phone"
    );
    clickAction(env5, { a: "phone-country-pick", scope: "pf-phone", inputId: "pf-phone", v: "BY" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes("Беларусь") &&
      env5.elements.get("main").innerHTML.includes("+375 ("),
      "expected picking BY region to switch label and format existing digits with +375"
    );
    const pfEmptyHtml = globalThis.EGE.phoneField.phoneFieldHTML({ scope: "pf-empty-chk", id: "pf-empty-chk", name: "phone", label: "Телефон", value: "", country: "RU" });
    assert(pfEmptyHtml.includes('value="+7 "') && pfEmptyHtml.includes("Россия"), "expected empty phone field to prefill '+7 ' automatically with Russia region");
    clickAction(env5, { a: "phone-country-pick", scope: "pf-phone", inputId: "pf-phone", v: "RU" });
    await flushMicrotasks(2);
    const pfPhoneInp = { id: "pf-phone", value: "9143210011", dataset: { phoneScope: "pf-phone", d: "pf.phone" } };
    env5.emitDoc("input", { target: pfPhoneInp });
    assert(pfPhoneInp.value === "+7 (914) 321-00-11", `expected #pf-phone live input to auto-prefix +7 mask, got ${pfPhoneInp.value}`);
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "pf-account-edit" },
          elements: {
            name: { value: "Кирилл Егоров" },
            grade: { value: "11 класс · ЕГЭ" },
            city: { value: "Якутск" },
            phone: { value: pfPhoneInp.value },
            goal: { value: "ЕГЭ по профилю на 90+" }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(4);
    assert(
      env5.elements.get("main").innerHTML.includes("Кирилл Егоров") &&
      !env5.elements.get("main").innerHTML.includes('id="pf-account-edit-form"'),
      "expected submitting #pf-account-edit-form to save student fields and collapse form"
    );
    clickAction(env5, { a: "pf-account-edit" });
    await flushMicrotasks(2);
    const savedProfHtml = env5.elements.get("main").innerHTML;
    assert(
      savedProfHtml.includes("Кирилл Егоров") &&
      savedProfHtml.includes('value="11 класс · ЕГЭ" selected') &&
      savedProfHtml.includes('value="Якутск" selected') &&
      savedProfHtml.includes("UTC+9") &&
      savedProfHtml.includes("+7 (914) 321-00-11") &&
      savedProfHtml.includes("ЕГЭ по профилю на 90+"),
      "expected student profile fields (name, grade, city, phone, goal) to persist after #pf-account-edit-form submit"
    );

    clickAction(env5, { a: "pf-city-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="pf-city-pick" data-v="Москва"'), "expected pf-city-toggle to open custom city dropdown");
    clickAction(env5, { a: "pf-city-pick", v: "Москва" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("UTC+3"), "expected picking Москва to switch timezone note to UTC+3");
    clickAction(env5, { a: "pf-city-pick", v: "Якутск" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("UTC+9"), "expected switching back to Якутск to show UTC+9");
    clickAction(env5, { a: "pf-account-edit-cancel" });
    await flushMicrotasks(1);

    // Привязка Telegram внутри профиля ученика (и проверка отвязки)
    clickAction(env5, { a: "pf-link-tg" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('id="pf-link-tg-inp"'), "expected pf-link-tg to open Telegram input in profile");
    env5.emitDoc("input", { target: { id: "pf-link-tg-inp", value: "@student_ykt", dataset: { d: "pf.linkTg" } } });
    clickAction(env5, { a: "pf-link-tg-save" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes("@student_ykt") &&
      env5.elements.get("main").innerHTML.includes("Привязан ✓"),
      "expected Telegram link to persist in student profile"
    );
    clickAction(env5, { a: "pf-unlink-tg" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Привязать Telegram"), "expected pf-unlink-tg to restore link button");

    // Переключение в режим преподавателя -> Личный кабинет преподавателя
    env5User = Object.assign({}, env5User, { role: "tutor", roles: ["tutor"] });
    env5Docs.profile = {
      workspaceMode: "tutor",
      name: "Анна Соколова",
      city: "Москва",
      timezone: "UTC+3",
      telegram: "@anna_srv_ege",
      whatsapp: "+7 (914) 210-05-11"
    };
    await reloadEnv5("#cabinet");
    if (env5.elements.get("modal-root").innerHTML.includes("Выберите рабочий режим")) {
      clickAction(env5, { a: "ws-mode-pick", mode: "tutor" });
      await flushMicrotasks(6);
    }

    const tutorMain1 = env5.elements.get("main").innerHTML;
    const tutorSideHtml = env5.elements.get("side-nav").innerHTML;
    const tutorTabHtml = env5.elements.get("tabbar").innerHTML;
    assert(
      tutorMain1.includes("Входящие заявки учеников") &&
      !tutorMain1.includes("Торг в реальном времени") &&
      tutorMain1.includes('id="tc-requests-table"') &&
      !tutorMain1.includes('class="card stack tc-req-section" id="tc-requests-table"') &&
      tutorMain1.includes("tc-req-card") &&
      tutorMain1.includes('id="tc-first-pending"') &&
      !tutorMain1.includes("Выплата после урока:") &&
      !tutorMain1.includes("Ожидает ответа") &&
      !tutorMain1.includes("На руки 94%") &&
      tutorMain1.includes("is-1row") &&
      !tutorMain1.includes("is-2rows") &&
      tutorMain1.includes("tc-diff-row") &&
      !tutorMain1.includes("Саха сирэ") &&
      !tutorMain1.includes("Личный кабинет преподавателя") &&
      !tutorMain1.includes("Live · SSE") &&
      !tutorMain1.includes("ваша цена") &&
      !tutorMain1.includes('id="tc-req-tbl-q"') &&
      !tutorMain1.includes("bb-data-table") &&
      !tutorMain1.includes("Быстрая правка") &&
      !tutorMain1.includes('data-a="tc-bump"') &&
      !tutorMain1.includes("3 колонки") &&
      !tutorMain1.includes("7 колонок"),
      "expected clean card-based Teacher Requests without Выплата после урока, Ожидает ответа, На руки 94% badge, or header clutter"
    );
    assert(!tutorMain1.includes("tc-role-bar") && !tutorMain1.includes('role="tablist"') && !tutorMain1.includes("tc-mobile-tabs"), "expected tc-role-bar, desktop tablist, and extra tc-mobile-tabs removed on Заявки");
    assert(
      tutorMain1.includes('class="tc-req-groups"') &&
      tutorMain1.includes('data-req-group="pending"') &&
      tutorMain1.includes("Ждут ответа") &&
      tutorMain1.includes('data-req-group="accepted"') &&
      tutorMain1.includes("Принятые"),
      "expected Все filter with mixed statuses to group pending and accepted requests into separate grids"
    );
    clickAction(env5, { a: "tc-req-tbl-filter", v: "pending" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("Ожидающие заявки учеников"), "expected pending filter to update requests heading");
    clickAction(env5, { a: "tc-req-tbl-filter", v: "accepted" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("Принятые заявки учеников"), "expected accepted filter to update requests heading");
    clickAction(env5, { a: "tc-req-tbl-filter", v: "all" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("Входящие заявки учеников"), "expected all filter to restore default requests heading");
    assert(
      env5.elements.get("top-balance-slot").hidden === false &&
      env5.elements.get("top-balance-slot").innerHTML.includes("is-tutor") &&
      env5.elements.get("top-balance-slot").innerHTML.includes('data-a="tc-deposit-open"') &&
      env5.elements.get("top-balance-slot").innerHTML.includes('data-a="tc-payout-open"') &&
      env5.elements.get("top-balance-slot").innerHTML.includes('data-a="tc-fees-open"') &&
      env5.elements.get("tutor-balance-dock").hidden === true &&
      env5.elements.get("tutor-balance-dock").innerHTML === "" &&
      env5.elements.get("side-foot").innerHTML.includes('id="side-balance-slot" class="side-bal-slot">') &&
      env5.elements.get("side-foot").innerHTML.includes("side-tutor-bal") &&
      env5.elements.get("side-foot").innerHTML.includes('data-a="tc-deposit-open"') &&
      env5.elements.get("side-foot").innerHTML.includes("Внести") &&
      env5.elements.get("side-foot").innerHTML.includes('data-a="tc-payout-open"') &&
      env5.elements.get("side-foot").innerHTML.includes('data-a="tc-fees-open"') &&
      !env5.elements.get("side-foot").innerHTML.includes("Вывести 94%") &&
      !env5.elements.get("side-foot").innerHTML.includes("Админ-панель") &&
      !env5.elements.get("side-foot").innerHTML.includes("side-role-seg") &&
      !env5.elements.get("side-foot").innerHTML.includes("side-site-links"),
      "expected teacher balance in #side-balance-slot bottom-left and mobile topbar with Внести + Вывести buttons, #tutor-balance-dock hidden, green button leading to fees, and no role switcher in sidebar footer"
    );
    assert(
      env5.elements.get("side-brand").innerHTML.includes("Вектор") &&
      !env5.elements.get("side-brand").innerHTML.includes("Кабинет преподавателя") &&
      !env5.elements.get("side-brand").innerHTML.includes("brand-sub"),
      "expected teacher #side-brand to show only Вектор without Кабинет преподавателя subtitle"
    );
    assert(env5.elements.get("side-subjects-wrap").hidden === true && env5.elements.get("side-subjects").innerHTML === "", "expected student ПРЕДМЕТЫ list hidden in tutor mode sidebar");
    assert(
      !tutorSideHtml.includes("Каталог") &&
      !tutorSideHtml.includes('data-v="teacher-agent"') &&
      tutorSideHtml.includes("Календарь") &&
      tutorSideHtml.includes("Общение") &&
      tutorSideHtml.includes("Ещё") &&
      !tutorTabHtml.includes("Поиск") &&
      tutorTabHtml.includes("Ещё"),
      "expected unified teacher sidebar to show Календарь, Общение, Ещё (without Каталог or ИИ), and mobile tabbar to move Поиск into Ещё"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    const expandedTutorSideHtml = env5.elements.get("side-nav").innerHTML;
    assert(
      !expandedTutorSideHtml.includes("Ученики ищут") &&
      !expandedTutorSideHtml.includes("Справочник") &&
      !expandedTutorSideHtml.includes("Выплаты") &&
      !tutorTabHtml.includes("Выплаты") &&
      expandedTutorSideHtml.includes('data-v="market"') &&
      expandedTutorSideHtml.includes("Поиск") &&
      expandedTutorSideHtml.includes("Заявки") &&
      expandedTutorSideHtml.includes('data-v="tutor-calendar"') &&
      expandedTutorSideHtml.includes('data-v="tutor-students-list"') &&
      expandedTutorSideHtml.includes("Ученики") &&
      tutorTabHtml.includes("Календарь") &&
      tutorTabHtml.includes(">ИИ<") &&
      !expandedTutorSideHtml.includes("ИИ-помощник") &&
      !tutorTabHtml.includes("ИИ-помощник") &&
      expandedTutorSideHtml.includes("Курсы") &&
      !tutorTabHtml.includes("Курсы") &&
      expandedTutorSideHtml.includes("Проверка") &&
      !tutorTabHtml.includes("Проверка") &&
      tutorTabHtml.includes('data-a="mobile-more-toggle"') &&
      (tutorTabHtml.match(/class="tab-btn"/g) || []).length === 5 &&
      !expandedTutorSideHtml.includes("Проверка ДЗ") &&
      !expandedTutorSideHtml.includes('data-v="tutor-profile"') &&
      !tutorTabHtml.includes('data-v="tutor-profile"') &&
      env5.elements.get("side-foot").innerHTML.includes('id="side-profile-btn"') &&
      env5.elements.get("side-foot").innerHTML.includes('data-v="tutor-profile"') &&
      env5.elements.get("top-profile").dataset.v === "tutor-profile",
      "expected expanded teacher desktop Ещё group + compact footer/topbar profile controls"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    let prevSideIdx = -1;
    for (const label of ["Календарь", "Общение", "Заявки", "Ученики", "Поиск", "Курсы", "Проверка", "Свернуть"]) {
      const sideIdx = expandedTutorSideHtml.indexOf(label);
      assert(sideIdx > prevSideIdx, `expected expanded teacher sidebar nav item in order: ${label}`);
      prevSideIdx = sideIdx;
    }
    let prevTabIdx = -1;
    for (const label of ["Заявки", "Календарь", "Общение", "ИИ", "Ещё"]) {
      const tabIdx = tutorTabHtml.indexOf(label);
      assert(tabIdx > prevTabIdx, `expected teacher mobile tabbar item in order: ${label}`);
      prevTabIdx = tabIdx;
    }
    clickAction(env5, { a: "mobile-more-toggle" });
    await flushMicrotasks(2);
    const swappedTabHtml = env5.elements.get("tabbar").innerHTML;
    assert(
      env5.elements.get("tabbar").dataset.tabPage === "1" &&
      env5.elements.get("tabbar").dataset.tabAnim === "fwd" &&
      !env5.elements.get("modal-root").innerHTML.includes("mobile-more") &&
      (swappedTabHtml.match(/class="tab-btn/g) || []).length === 5 &&
      swappedTabHtml.includes('data-a="mobile-more-back"') &&
      swappedTabHtml.includes("Назад") &&
      swappedTabHtml.includes('data-v="tutor-homework"') &&
      swappedTabHtml.includes('data-v="tutor-courses"') &&
      swappedTabHtml.includes('data-v="market"') &&
      swappedTabHtml.includes('data-v="tutor-students-list"'),
      "expected Ещё to swap #tabbar in place to 5 tabs (Назад, Проверка, Курсы, Поиск, Ученики) without modal popup"
    );
    let prevSwapIdx = -1;
    for (const label of ["Назад", "Проверка", "Курсы", "Поиск", "Ученики"]) {
      const idx = swappedTabHtml.indexOf(label);
      assert(idx > prevSwapIdx, `expected swapped teacher mobile tabbar item in order: ${label}`);
      prevSwapIdx = idx;
    }
    clickAction(env5, { a: "go", v: "tutor-courses", fromNav: true });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("tabbar").dataset.tabPage === "1" &&
      !env5.elements.get("tabbar").dataset.tabAnim &&
      env5.elements.get("tabbar").innerHTML.includes('data-v="tutor-courses" aria-current="page"') &&
      env5.elements.get("tabbar").innerHTML.includes('data-a="mobile-more-back"'),
      "expected navigating to Курсы from Page 1 to keep #tabbar on Page 1 with Курсы active and no replay animation"
    );
    clickAction(env5, { a: "mobile-more-back" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("tabbar").dataset.tabPage === "0" &&
      env5.elements.get("tabbar").dataset.tabAnim === "back" &&
      env5.elements.get("tabbar").innerHTML.includes('data-a="mobile-more-toggle" aria-current="page"') &&
      env5.elements.get("tabbar").innerHTML.includes("Заявки"),
      "expected Назад to return #tabbar to Page 0 with Ещё highlighted active for Курсы"
    );
    clickAction(env5, { a: "go", v: "tutor-requests", fromNav: true });
    await flushMicrotasks(3);
    const tutorReqMainHtml = env5.elements.get("main").innerHTML;
    assert(
      !tutorReqMainHtml.includes("Новые заявки") &&
      !tutorReqMainHtml.includes("Ставка в анкете") &&
      !tutorReqMainHtml.includes("Чистый доход (94%)"),
      "expected Заявки view not to show KPI cards (moved to Выплаты)"
    );
    assert(expandedTutorSideHtml.includes('data-a="tc-jump-pending"') && expandedTutorSideHtml.includes("side-badge-jump"), "expected clickable pending badge (2) next to Заявки in expanded left sidebar");

    // Клик по зелёной кнопке открывает Выплаты, а клик по цифре 2 (tc-jump-pending) с другой страницы автоматически возвращает на Заявки
    clickAction(env5, { a: "tc-fees-open" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("tc-wallet"), "expected clicking green button to navigate to Выплаты view");
    clickAction(env5, { a: "tc-jump-pending" });
    await flushMicrotasks(3);
    assert(env5.elements.get("main").innerHTML.includes('id="tc-first-pending"') && env5.elements.get("side-nav").innerHTML.includes("side-nav-more-btn is-active"), "expected clicking pending count badge (2) to auto-jump straight to Заявки");
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-requests" aria-current="page"'), "expected expanded Ещё to mark Заявки aria-current=page");
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);

    // Вкладка «Общение» в баре преподавателя и переход по mc-expand
    clickAction(env5, { a: "go", v: "tutor-comm" });
    await flushMicrotasks(3);
    const tutorCommMainHtml = env5.elements.get("main").innerHTML;
    assert(
      !tutorCommMainHtml.includes('<h1 class="h1">Общение</h1>') &&
      !tutorCommMainHtml.includes('id="tc-comm-mode-seg"') &&
      tutorCommMainHtml.includes('id="tc-tg-shell"') &&
      !tutorCommMainHtml.includes('data-a="tc-tg-menu-toggle"') &&
      !tutorCommMainHtml.includes('class="tc-tg-menu-btn"') &&
      !tutorCommMainHtml.includes('class="tc-tg-drawer"') &&
      tutorCommMainHtml.includes('width="26" height="26"') &&
      tutorCommMainHtml.includes("Все чаты") &&
      tutorCommMainHtml.includes("Ученики") &&
      tutorCommMainHtml.includes("Группы") &&
      tutorCommMainHtml.includes("Избранное") &&
      tutorCommMainHtml.includes("Непрочитанные") &&
      tutorCommMainHtml.includes('id="comm-chat-workspace"') &&
      tutorCommMainHtml.includes("Поиск чатов") &&
      tutorCommMainHtml.includes('aria-label="Чаты с учениками"') &&
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-comm" aria-current="page"') &&
      env5.elements.get("tabbar").innerHTML.includes('data-v="tutor-comm" aria-current="page"'),
      "expected tutor Общение nav tab to open folder rail + chat workspace without 3-line drawer and mark sidebar + mobile tabbar active"
    );
    const taApiForGroups = globalThis.EGE.views && globalThis.EGE.views.teacherAgent;
    const savedGetGroups = taApiForGroups && taApiForGroups.getGroupsCatalog;
    if (taApiForGroups && typeof savedGetGroups === "function") {
      try {
        taApiForGroups.getGroupsCatalog = () => [];
        clickAction(env5, { a: "tc-comm-mode", v: "groups" });
        await flushMicrotasks(2);
        const tutorCommEmptyGrpHtml = env5.elements.get("main").innerHTML;
        assert(
          tutorCommEmptyGrpHtml.includes('id="tc-comm-groups"') &&
          !tutorCommEmptyGrpHtml.includes("has-active-thread") &&
          tutorCommEmptyGrpHtml.includes('class="comm-chat-sidebar tc-grp-sidebar"') &&
          tutorCommEmptyGrpHtml.includes('id="tc-grp-search"') &&
          tutorCommEmptyGrpHtml.includes('placeholder="Поиск чатов"') &&
          tutorCommEmptyGrpHtml.includes("Учебных групп пока нет"),
          "expected empty Группы tab to keep .comm-chat-sidebar and Поиск чатов search bar visible on mobile"
        );
      } finally {
        taApiForGroups.getGroupsCatalog = savedGetGroups;
        clickAction(env5, { a: "tc-comm-mode", v: "students" });
        await flushMicrotasks(2);
      }
    }
    clickAction(env5, { a: "mc-open-thread", mcMode: "page", threadId: "booking:req-srv-2", bookingId: "req-srv-2" });
    await flushMicrotasks(4);
    const tutorUnpaidChatHtml = env5.elements.get("main").innerHTML;
    assert(
      tutorUnpaidChatHtml.includes("Не оплачен") &&
      tutorUnpaidChatHtml.includes("mc-pay-remind-btn") &&
      tutorUnpaidChatHtml.includes('data-a="mc-remind-payment"') &&
      tutorUnpaidChatHtml.includes("Напомнить об оплате") &&
      tutorUnpaidChatHtml.includes('data-a="mc-quick-reply"') &&
      tutorUnpaidChatHtml.includes("Подойдёт ли время?"),
      "expected empty unpaid tutor thread to display orange Напомнить об оплате CTA and starter quick-reply pills"
    );
    clickAction(env5, { a: "mc-remind-payment", threadId: "booking:req-srv-2", bookingId: "req-srv-2" });
    await flushMicrotasks(8);
    const tutorAfterPayRemHtml = env5.elements.get("main").innerHTML;
    assert(
      tutorAfterPayRemHtml.includes("Напоминание об оплате") &&
      tutorAfterPayRemHtml.includes("mc-notice-bar") &&
      !tutorAfterPayRemHtml.includes('data-a="mc-quick-reply"') &&
      !tutorAfterPayRemHtml.includes("Подойдёт ли время?") &&
      !tutorAfterPayRemHtml.includes("mc-quick-row"),
      "expected mc-remind-payment to post payment reminder bubble, show notice bar, and hide starter quick-reply pills after first message"
    );
    assert(
      globalThis.EGE.views.messenger.listThreads()[0].threadId === "booking:req-srv-2" &&
      tutorAfterPayRemHtml.indexOf("Тимур К.") < tutorAfterPayRemHtml.indexOf("Алина С.") &&
      tutorAfterPayRemHtml.indexOf("Тимур К.") < tutorAfterPayRemHtml.indexOf("Дарья В."),
      "expected Тимур К. to move to top of listThreads and #comm-chat-workspace after sending payment reminder"
    );
    clickAction(env5, { a: "mc-open-thread", mcMode: "page", threadId: "booking:req-srv-3", bookingId: "req-srv-3" });
    await flushMicrotasks(4);
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "comm-chat-send", threadId: "booking:req-srv-3" },
          querySelector: () => ({ value: "Добрый день, Дарья!" })
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    assert(
      globalThis.EGE.views.messenger.listThreads()[0].threadId === "booking:req-srv-3" &&
      globalThis.EGE.views.messenger.listThreads()[1].threadId === "booking:req-srv-2",
      "expected Дарья В. to move to top ahead of Тимур К. after tutor sends a chat message"
    );
    const daryaSentHtml = env5.elements.get("main").innerHTML;
    assert(
      daryaSentHtml.includes('data-receipt="sent"') &&
      daryaSentHtml.includes('mc-receipt is-sent') &&
      daryaSentHtml.includes('title="Отправлено"') &&
      !daryaSentHtml.includes('data-receipt="read"'),
      "expected newly sent tutor message to show single checkmark (Отправлено)"
    );
    globalThis.EGE.views.messenger.onRealtimeEvent({
      eventType: "chat.read",
      payload: {
        threadId: "booking:req-srv-3",
        readerRole: "student",
        updated: 1
      }
    });
    await flushMicrotasks(2);
    const daryaReadHtml = env5.elements.get("main").innerHTML;
    const daryaPaneSlice = daryaReadHtml.slice(daryaReadHtml.indexOf('class="comm-chat-pane"'));
    assert(
      daryaReadHtml.includes('data-receipt="read"') &&
      daryaReadHtml.includes('mc-receipt is-read') &&
      daryaReadHtml.includes('title="Прочитано"') &&
      daryaPaneSlice.includes('data-receipt="read"') &&
      !daryaPaneSlice.includes('data-receipt="sent"'),
      "expected chat.read event to flip Дарья В. outgoing bubble and preview to double checkmark (Прочитано)"
    );
    globalThis.EGE.views.messenger.onRealtimeEvent({
      eventType: "chat.message",
      payload: {
        threadId: "booking:req-srv-1",
        message: {
          id: "rt-msg-alina-1",
          threadId: "booking:req-srv-1",
          senderRole: "student",
          senderName: "Алина С.",
          body: "Здравствуйте, когда урок?",
          createdAt: new Date(Math.max(Date.now(), Date.parse("2026-11-24T10:05:00Z")) + 2000).toISOString()
        }
      }
    });
    await flushMicrotasks(2);
    assert(
      globalThis.EGE.views.messenger.listThreads()[0].threadId === "booking:req-srv-1" &&
      globalThis.EGE.views.messenger.listThreads()[1].threadId === "booking:req-srv-3" &&
      globalThis.EGE.views.messenger.listThreads()[2].threadId === "booking:req-srv-2",
      "expected Алина С. to jump to #1 ahead of Дарья В. and Тимур К. when student message arrives"
    );
    const commHtmlOnRt = env5.elements.get("main").innerHTML;
    assert(
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-comm"') &&
      env5.elements.get("side-nav").innerHTML.includes(">1<") &&
      env5.elements.get("tabbar").innerHTML.includes('data-v="tutor-comm"') &&
      env5.elements.get("tabbar").innerHTML.includes('<i class="tab-badge">1</i>') &&
      env5.elements.get("top-notifs-cnt").hidden === false &&
      Number(env5.elements.get("top-notifs-cnt").textContent) >= 1 &&
      env5.elements.get("side-notifs-cnt").hidden === false &&
      env5.elements.get("toast").innerHTML.includes("Сообщение от ученика: Алина С.") &&
      commHtmlOnRt.includes('class="comm-mobile-chip-dot num"') &&
      commHtmlOnRt.includes(">1<") &&
      commHtmlOnRt.includes('class="mc-thread-badge num">1<') &&
      commHtmlOnRt.includes('class="mc-avatar-wrap"') &&
      commHtmlOnRt.includes('class="mc-avatar-unread num"'),
      "expected incoming student message to show unread badges in sidebar, tabbar, bell, mobile chip rail, compact avatar corner, and side toast"
    );
    clickAction(env5, { a: "notif-open" });
    await flushMicrotasks(2);
    const tutorChatNotifModal = env5.elements.get("modal-root").innerHTML;
    const chatNotifMatch = /data-a="notif-open-thread" data-id="([^"]+)"/.exec(tutorChatNotifModal);
    assert(
      tutorChatNotifModal.includes("Сообщение от ученика: Алина С.") &&
      tutorChatNotifModal.includes("Здравствуйте, когда урок?") &&
      tutorChatNotifModal.includes("Открыть чат →") &&
      Boolean(chatNotifMatch),
      "expected bell notifications modal to show clickable student chat notification"
    );
    clickAction(env5, { a: "notif-open-thread", id: chatNotifMatch[1], threadId: "booking:req-srv-1", bookingId: "req-srv-1" });
    await flushMicrotasks(4);
    assert(
      !env5.elements.get("modal-root").innerHTML.trim() &&
      env5.elements.get("main").innerHTML.includes("Здравствуйте, когда урок?") &&
      globalThis.EGE.views.messenger.totalUnreadCount() === 0 &&
      !env5.elements.get("tabbar").innerHTML.includes('<i class="tab-badge">1</i>'),
      "expected clicking notif-open-thread to open student chat, clear bell notification, and clear unread badge"
    );
    const bellHiddenBeforeCatchup = env5.elements.get("top-notifs-cnt").hidden;
    const bellCntBeforeCatchup = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    globalThis.EGE.views.messenger.onRealtimeEvent({
      eventType: "chat.message",
      _catchup: true,
      payload: {
        threadId: "booking:req-srv-1",
        message: {
          id: "rt-catchup-old",
          threadId: "booking:req-srv-1",
          senderRole: "student",
          senderName: "Алина С.",
          body: "Старое catchup-сообщение",
          createdAt: "2026-11-24T08:00:00Z"
        }
      }
    });
    await flushMicrotasks(2);
    assert(
      globalThis.EGE.views.messenger.totalUnreadCount() === 0 &&
      !env5.elements.get("tabbar").innerHTML.includes('<i class="tab-badge">1</i>') &&
      env5.elements.get("top-notifs-cnt").hidden === bellHiddenBeforeCatchup &&
      (Number(env5.elements.get("top-notifs-cnt").textContent) || 0) === bellCntBeforeCatchup,
      "expected SSE connected _catchup event not to re-increment unread count or bell notifications"
    );
    clickAction(env5, { a: "go", v: "fees" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "mc-expand" });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("main").innerHTML.includes('id="comm-chat-workspace"') &&
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-comm" aria-current="page"'),
      "expected mc-expand in tutor mode to open Общение (tutor-comm)"
    );
    clickAction(env5, { a: "go", v: "tutor-requests" });
    await flushMicrotasks(3);

    clickAction(env5, { a: "tc-req-step", id: "req-srv-1", step: "50" });
    await flushMicrotasks(2);
    const steppedReqHtml = env5.elements.get("main").innerHTML;
    assert(
      hasNum(steppedReqHtml, "1 150 ₽/ч") &&
      steppedReqHtml.includes('class="btn sm" data-a="tc-req-counter" data-id="req-srv-1"') &&
      hasNum(steppedReqHtml, "Отправить контр-ставку 1 150 ₽") &&
      !steppedReqHtml.includes('data-a="tc-req-accept" data-id="req-srv-1"'),
      "expected tc-req-step to step incoming offer +50 and swap Подтвердить button for blue Отправить контр-ставку CTA"
    );

    // Regression: booking with offerPrice: 0 must step from profile price, never jump to 50
    const tcZeroState = globalThis.EGE._tutorCab.tState();
    const prevReqsList = Array.isArray(tcZeroState.requests) ? tcZeroState.requests.slice() : [];
    const reqZeroId = "tc-req-zero";
    tcZeroState.requests = prevReqsList.concat([{
      id: reqZeroId,
      studentName: "Тест Ноль",
      exam: "ЕГЭ",
      subjectName: "Биология",
      format: "Онлайн",
      dow: "3",
      dayLabel: "Ср, 25 нояб.",
      hour: "15:00",
      offerPrice: 0,
      counterPrice: 0,
      tutorPrice: 1200,
      status: "pending"
    }]);
    clickAction(env5, { a: "tc-req-step", id: reqZeroId, step: "50" });
    await flushMicrotasks(1);
    assert(
      hasNum(env5.elements.get("main").innerHTML, "Отправить контр-ставку 1 250 ₽") &&
      !hasNum(env5.elements.get("main").innerHTML, "Отправить контр-ставку 50 ₽"),
      "expected tc-req-step on offerPrice:0 booking to step from profile rate (1250), never 50"
    );
    tcZeroState.requests = prevReqsList;

    clickAction(env5, { a: "tc-req-accept", id: "req-srv-1" });
    await flushMicrotasks(14);
    const afterAcceptHtml = env5.elements.get("main").innerHTML;
    assert(
      afterAcceptHtml.includes("is-icon-only") &&
      afterAcceptHtml.includes("is-hold-add") &&
      afterAcceptHtml.includes("tc-connect-row") &&
      afterAcceptHtml.includes("tc-connect-btn") &&
      afterAcceptHtml.includes("<span>Подключиться</span>") &&
      !afterAcceptHtml.includes("Подключиться к Яндекс Телемосту") &&
      afterAcceptHtml.includes("https://telemost.yandex.ru/j/") &&
      afterAcceptHtml.includes("Автоуведомление") &&
      afterAcceptHtml.includes('data-a="tc-lesson-notify-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" aria-pressed="true"') &&
      afterAcceptHtml.includes("tc-switch-pill is-on") &&
      afterAcceptHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="24h" aria-pressed="true"') &&
      afterAcceptHtml.includes(">24 ч<") &&
      afterAcceptHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="1h" aria-pressed="true"') &&
      afterAcceptHtml.includes(">1 ч<") &&
      afterAcceptHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="15m" aria-pressed="false"') &&
      afterAcceptHtml.includes(">15 мин<") &&
      afterAcceptHtml.includes("https://wa.me/") &&
      afterAcceptHtml.includes("https://t.me/") &&
      afterAcceptHtml.includes("https://max.ru/") &&
      env5.elements.get("toast").innerHTML.includes("Урок подтверждён") &&
      afterAcceptHtml.includes("tc-sched-box") &&
      afterAcceptHtml.includes("Бот Вектора: ученик хочет заниматься в 16:00 в среду и четверг каждую неделю") &&
      afterAcceptHtml.includes('data-a="tc-sched-accept" data-id="req-srv-3"'),
      "expected tc-req-accept to render icon-only hold-to-add logos, Telemost join CTA, synced Вкл + default 24h+1h blue pills, and Bot schedule card"
    );
    assert(
      afterAcceptHtml.includes("tc-pay-box is-unpaid") &&
      afterAcceptHtml.includes("Не оплачено") &&
      afterAcceptHtml.includes('data-a="tc-pay-remind" data-id="req-srv-1"') &&
      afterAcceptHtml.includes("Уведомить об оплате") &&
      !afterAcceptHtml.includes("Отметить оплату") &&
      !afterAcceptHtml.includes('data-a="tc-pay-toggle"'),
      "expected accepted card to display automatic unpaid status and Уведомить об оплате button without manual pay toggle"
    );
    clickAction(env5, { a: "tc-pay-remind", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    const payRemindedHtml = env5.elements.get("main").innerHTML;
    assert(
      payRemindedHtml.includes("Напоминание отправлено") &&
      payRemindedHtml.includes("tc-pay-notify-btn is-sent is-cooldown is-just-sent") &&
      payRemindedHtml.includes("tc-pay-check") &&
      payRemindedHtml.includes("disabled") &&
      env5.elements.get("toast").innerHTML.includes("Уведомление об оплате отправлено"),
      "expected tc-pay-remind to show animated checkmark confirmation, disable repeat button, and trigger side notification"
    );
    clickAction(env5, { a: "tc-pay-remind", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    const tcCabSt = globalThis.EGE._tutorCab.tState();
    assert(
      tcCabSt.lessonPayments &&
      tcCabSt.lessonPayments["req-srv-1"] &&
      tcCabSt.lessonPayments["req-srv-1"].remindCount === 1,
      "expected immediate repeat click on tc-pay-remind to be blocked during 10-minute cooldown"
    );
    const midCooldownHtml = globalThis.EGE._tutorCab.renderLessonPaymentHTML(
      tcCabSt,
      { id: "req-srv-1-cd", payRemindedAt: Date.now() - 3 * 60 * 1000, offerPrice: 1200 },
      null
    );
    assert(
      midCooldownHtml.includes("is-cooldown") &&
      midCooldownHtml.includes("disabled") &&
      midCooldownHtml.includes("Повторно через") &&
      midCooldownHtml.includes('data-tc-pay-remind-cd="req-srv-1-cd"') &&
      /0(?:6:59|7:00)/.test(midCooldownHtml),
      "expected active 10-minute cooldown after toast animation to display live MM:SS countdown"
    );
    const expiredCooldownHtml = globalThis.EGE._tutorCab.renderLessonPaymentHTML(
      tcCabSt,
      { id: "req-srv-1-expired", payRemindedAt: Date.now() - 11 * 60 * 1000, offerPrice: 1200 },
      null
    );
    assert(
      expiredCooldownHtml.includes("Напомнить об оплате ещё раз") &&
      !expiredCooldownHtml.includes("is-cooldown") &&
      !expiredCooldownHtml.includes("disabled"),
      "expected tc-pay-remind button to re-enable cleanly after 10 minutes"
    );
    tcCabSt.lessonPayments["req-srv-1"].remindedAt = Date.now() - 11 * 60 * 1000;
    const req1Pay = globalThis.EGE._tutorCab.findReq("req-srv-1");
    if (req1Pay) req1Pay.payRemindedAt = Date.now() - 11 * 60 * 1000;
    globalThis.EGE._tutorCab.saveState();
    clickAction(env5, { a: "tc-pay-remind", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    assert(
      tcCabSt.lessonPayments["req-srv-1"].remindCount === 2,
      "expected tc-pay-remind after 10-minute cooldown to allow resending and increment remindCount"
    );
    const payRemindCssText = readFileText("frontend/styles/marketplace.css");
    assert(
      payRemindCssText.includes(".tc-pay-notify-btn.is-just-sent") &&
      payRemindCssText.includes(".tc-pay-notify-btn.is-cooldown") &&
      payRemindCssText.includes("@keyframes tc-pay-mark-draw"),
      "expected animated checkmark and cooldown CSS rules in marketplace.css"
    );
    clickAction(env5, { a: "tc-lesson-lead-toggle", id: "req-srv-1", stuId: "srv-stu-501", v: "15m" });
    await flushMicrotasks(1);
    const all3LeadsHtml = env5.elements.get("main").innerHTML;
    assert(
      all3LeadsHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="24h" aria-pressed="true"') &&
      all3LeadsHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="1h" aria-pressed="true"') &&
      all3LeadsHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="15m" aria-pressed="true"'),
      "expected selecting 15m timing to allow all 3 timings (24h, 1h, 15m) enabled simultaneously"
    );
    clickAction(env5, { a: "tc-lesson-notify-toggle", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    const notifyOffHtml = env5.elements.get("main").innerHTML;
    assert(
      notifyOffHtml.includes('data-a="tc-lesson-notify-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" aria-pressed="false"') &&
      notifyOffHtml.includes("tc-switch-pill is-anim-off") &&
      notifyOffHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="24h" aria-pressed="false"') &&
      notifyOffHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="1h" aria-pressed="false"') &&
      notifyOffHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="15m" aria-pressed="false"'),
      "expected turning Выкл to clear all 3 lead pills and emit is-anim-off"
    );
    clickAction(env5, { a: "tc-lesson-lead-toggle", id: "req-srv-1", stuId: "srv-stu-501", v: "15m" });
    await flushMicrotasks(1);
    const notifySyncOnHtml = env5.elements.get("main").innerHTML;
    assert(
      notifySyncOnHtml.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="15m" aria-pressed="true"') &&
      notifySyncOnHtml.includes('data-a="tc-lesson-notify-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" aria-pressed="true"') &&
      notifySyncOnHtml.includes("tc-switch-pill is-on is-anim-on"),
      "expected picking a timing while Выкл to turn Вкл automatically with is-anim-on"
    );
    clickAction(env5, { a: "tc-lesson-notify-toggle", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-lesson-notify-toggle", id: "req-srv-1", stuId: "srv-stu-501" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes('data-a="tc-lesson-notify-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" aria-pressed="true"') &&
      env5.elements.get("main").innerHTML.includes("tc-switch-pill is-on is-anim-on") &&
      env5.elements.get("main").innerHTML.includes('data-a="tc-lesson-lead-toggle" data-id="req-srv-1" data-stu-id="srv-stu-501" data-v="15m" aria-pressed="true"'),
      "expected toggling Выкл -> Вкл to restore last selected timings and emit is-anim-on"
    );
    clickAction(env5, { a: "tc-sched-alt-open", id: "req-srv-3" });
    await flushMicrotasks(2);
    const schedAlt3Html = env5.elements.get("main").innerHTML;
    assert(
      schedAlt3Html.includes("Изменить расписание") &&
      schedAlt3Html.includes('data-a="tc-sched-save" data-id="req-srv-3"') &&
      schedAlt3Html.includes('data-hour="00:00"') &&
      schedAlt3Html.includes('data-hour="23:00"'),
      "expected tc-sched-alt-open to reveal inline 1-7 day and 24-hour schedule editor with save and propose controls"
    );
    clickAction(env5, { a: "tc-sched-alt-send", id: "req-srv-3" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Предложили ученику"), "expected tc-sched-alt-send to notify student of tutor alternative dates");

    assert(
      afterAcceptHtml.includes('class="tc-req-slot-btn" data-a="tc-sched-alt-open" data-id="req-srv-1"'),
      "expected accepted request without schedulePlan to render clickable date/time button"
    );
    clickAction(env5, { a: "tc-sched-alt-open", id: "req-srv-1" });
    await flushMicrotasks(2);
    const openReq1Html = env5.elements.get("main").innerHTML;
    assert(
      openReq1Html.includes('data-sched-editor="req-srv-1"') &&
      openReq1Html.includes('data-a="tc-sched-alt-day" data-id="req-srv-1" data-dow="6"') &&
      openReq1Html.includes('data-a="tc-sched-save" data-id="req-srv-1"'),
      "expected clicking accepted slot date on req-srv-1 to open inline schedule editor"
    );
    clickAction(env5, { a: "tc-sched-alt-day", id: "req-srv-1", dow: "6" });
    clickAction(env5, { a: "tc-sched-alt-day", id: "req-srv-1", dow: "5" });
    clickAction(env5, { a: "tc-sched-alt-hour", id: "req-srv-1", hour: "18:00" });
    clickAction(env5, { a: "tc-sched-save", id: "req-srv-1" });
    await flushMicrotasks(2);
    const savedReq1Html = env5.elements.get("main").innerHTML;
    const req1Saved = globalThis.EGE._tutorCab.findReq("req-srv-1");
    const stAlinaSaved = (globalThis.EGE._tutorCab.tState().students || []).find((s) => s.id === "srv-stu-501");
    assert(
      req1Saved &&
      req1Saved.dow === "5" &&
      req1Saved.hour === "18:00" &&
      req1Saved.schedulePlan &&
      req1Saved.schedulePlan.status === "confirmed" &&
      savedReq1Html.includes("Пт") &&
      savedReq1Html.includes("18:00") &&
      !savedReq1Html.includes('data-sched-editor="req-srv-1"') &&
      stAlinaSaved &&
      stAlinaSaved.lessonDay === "Пятница" &&
      stAlinaSaved.lessonTime === "18:00",
      "expected tc-sched-save to update accepted request schedule, student lesson day/time, and close editor"
    );
    clickAction(env5, { a: "tc-sched-alt-open", id: "req-srv-1" });
    clickAction(env5, { a: "tc-sched-alt-day", id: "req-srv-1", dow: "5" });
    clickAction(env5, { a: "tc-sched-alt-day", id: "req-srv-1", dow: "6" });
    clickAction(env5, { a: "tc-sched-alt-hour", id: "req-srv-1", hour: "16:00" });
    clickAction(env5, { a: "tc-sched-save", id: "req-srv-1" });
    await flushMicrotasks(2);
    assert(
      req1Saved.dow === "6" && req1Saved.hour === "16:00",
      "expected round-trip schedule restore to Saturday 16:00 for downstream calendar check"
    );
    delete req1Saved.dows;
    delete req1Saved.schedulePlan;
    req1Saved.dayLabel = "Сб, 14 нояб.";
    if (stAlinaSaved) {
      stAlinaSaved.lessonDay = "Воскресенье";
      stAlinaSaved.lessonTime = "10:00";
    }
    globalThis.EGE._tutorCab.saveState();

    const reqTabHtml = env5.elements.get("main").innerHTML;
    assert(
      !reqTabHtml.includes("Свободные окна") &&
      !reqTabHtml.includes('data-a="tc-slot-toggle"'),
      "expected tutor-home (Заявки) NOT to render Свободные окна once moved into search profiles"
    );

    // Профиль: список профилей с раскрытием редактора и 7-дневных «Свободных окон» внутри карточки по кнопке «Редактировать»
    clickAction(env5, { a: "go", v: "tutor-profile" });
    await flushMicrotasks(2);
    const collapsedProfHtml = env5.elements.get("main").innerHTML;
    assert(
      collapsedProfHtml.includes('id="tc-account-section"') &&
      collapsedProfHtml.includes('id="tc-search-profiles-section"') &&
      collapsedProfHtml.includes('data-a="tc-sp-select" data-id="tut-srv-main"') &&
      collapsedProfHtml.includes("Редактировать") &&
      collapsedProfHtml.includes('data-a="tc-bump"') &&
      collapsedProfHtml.includes("tc-sp-bump-btn") &&
      !collapsedProfHtml.includes('id="tc-sp-editor"') &&
      !collapsedProfHtml.includes('id="tc-sp-slots-box"') &&
      !collapsedProfHtml.includes('data-a="tc-slot-toggle"'),
      "expected search profile editor and Свободные окна to stay collapsed inside card until Редактировать is clicked"
    );
    clickAction(env5, { a: "tc-sp-select", id: "tut-srv-main" });
    await flushMicrotasks(2);
    const tcProfHtml = env5.elements.get("main").innerHTML;
    const activeCardIdx = tcProfHtml.indexOf("tc-sp-card is-active is-editing");
    const editorIdx = tcProfHtml.indexOf('id="tc-sp-editor"');
    const slotsCss = readFileText("frontend/styles/marketplace.css");
    assert(
      activeCardIdx >= 0 &&
      editorIdx > activeCardIdx &&
      !tcProfHtml.includes("Профиль hh") &&
      !tcProfHtml.includes("hh-multi-chips") &&
      !tcProfHtml.includes("tc-skill-toggle") &&
      !tcProfHtml.includes('data-a="tc-autobump-hour"') &&
      !tcProfHtml.includes("sakha-pattern") &&
      tcProfHtml.includes('data-a="tc-sp-close-edit"') &&
      tcProfHtml.includes("Свернуть") &&
      (tcProfHtml.match(/>Свернуть</g) || []).length === 1 &&
      (tcProfHtml.match(/class="day-cir/g) || []).length === 7 &&
      slotsCss.includes(".tc-sp-slots-box .cal-days.is-7days") &&
      slotsCss.includes("grid-template-columns: repeat(7, minmax(0, 1fr))") &&
      tcProfHtml.includes('data-a="tc-bump"') &&
      tcProfHtml.includes("tc-sp-bump-btn") &&
      tcProfHtml.includes("Поднять") &&
      !tcProfHtml.includes("tc-autobump-card") &&
      !tcProfHtml.includes("Автоподнятие 24 ч активно") &&
      tcProfHtml.includes("tc-prof-compact-card") &&
      tcProfHtml.includes("tc-prof-compact-foot") &&
      tcProfHtml.indexOf("tc-hh-meter") < tcProfHtml.indexOf("tc-prof-preview-btn") &&
      !tcProfHtml.includes('class="card stack tc-profile-form"') &&
      tcProfHtml.includes('class="stack tc-profile-form"') &&
      tcProfHtml.includes("Заполненность профиля") &&
      tcProfHtml.includes("tc-hh-meter") &&
      tcProfHtml.includes("hh-multi-x") &&
      tcProfHtml.includes("stu-hero-card") &&
      tcProfHtml.includes('data-a="tc-account-edit"') &&
      tcProfHtml.includes("Добавить фото") &&
      !tcProfHtml.includes('id="tc-account-edit-form"') &&
      !tcProfHtml.includes('data-a="tc-city-pick"') &&
      !tcProfHtml.includes("Выбор города") &&
      tcProfHtml.includes("Москва, Стамбул (UTC+3)") &&
      tcProfHtml.includes('id="tc-hh-exp"') &&
      tcProfHtml.includes("Стаж, лет") &&
      tcProfHtml.includes("required") &&
      !tcProfHtml.includes("Ср. балл ЕГЭ") &&
      !tcProfHtml.includes('id="tc-hh-avg"') &&
      !tcProfHtml.includes("На 85+ / 100") &&
      !tcProfHtml.includes('id="tc-hh-high"') &&
      tcProfHtml.includes("tc-messengers-box") &&
      tcProfHtml.includes("stu-linked-card") &&
      tcProfHtml.includes("stu-link-list") &&
      tcProfHtml.includes("stu-link-row is-linked") &&
      tcProfHtml.includes("stu-link-badge") &&
      tcProfHtml.includes("Привязан ✓") &&
      !tcProfHtml.includes("сможем настроить уведомления для вас") &&
      !tcProfHtml.includes('id="tc-hh-tg"') &&
      !tcProfHtml.includes('id="tc-hh-google"') &&
      tcProfHtml.includes('data-a="tc-messenger-unlink" data-ch="telegram"') &&
      tcProfHtml.includes("Google") &&
      tcProfHtml.includes("Telegram") &&
      !tcProfHtml.includes("WhatsApp") &&
      !tcProfHtml.includes(">MAX<") &&
      !tcProfHtml.includes("ВКонтакте") &&
      !tcProfHtml.includes("из 4") &&
      !tcProfHtml.includes('id="tc-verification-sec"') &&
      !tcProfHtml.includes('id="tc-diploma-file"') &&
      tcProfHtml.includes('id="tc-sp-slots-box"') &&
      tcProfHtml.includes("00:00–23:00") &&
      tcProfHtml.includes("Свободные окна") &&
      (tcProfHtml.match(/data-a="tc-slot-toggle"/g) || []).length === 24 &&
      tcProfHtml.includes('data-hour="00:00"') &&
      tcProfHtml.includes('data-hour="08:00"') &&
      tcProfHtml.includes('data-hour="23:00"'),
      "expected unified Profile builder matching student Google+Telegram linked accounts design without WhatsApp/MAX/VK or 4-account counter"
    );
    clickAction(env5, { a: "tc-account-edit" });
    await flushMicrotasks(1);
    const editFormHtml = env5.elements.get("main").innerHTML;
    assert(
      editFormHtml.includes('id="tc-account-edit-form"') &&
      editFormHtml.includes("Часовой пояс (UTC)") &&
      editFormHtml.includes('id="tc-timezone"'),
      "expected clicking tc-account-edit to reveal collapsible account edit form with timezone selector"
    );
    clickAction(env5, { a: "tc-tz-toggle" });
    await flushMicrotasks(1);
    const tzMenuHtml = env5.elements.get("main").innerHTML;
    assert(
      (tzMenuHtml.match(/data-a="tc-tz-pick"/g) || []).length === 24 &&
      tzMenuHtml.includes("Якутск, Токио, Сеул (UTC+9)") &&
      tzMenuHtml.includes("Москва, Стамбул (UTC+3)") &&
      tzMenuHtml.includes("Лондон, Дублин (UTC+0)") &&
      tzMenuHtml.includes("Нью-Йорк, Торонто (UTC-5)"),
      "expected timezone menu to show all 24 UTC zones including Якутск, Токио, Сеул (UTC+9) and Москва default"
    );
    clickAction(env5, { a: "tc-tz-pick", v: "UTC+7" });
    await flushMicrotasks(1);
    assert(
      globalThis.EGE._tutorCab.tState().account.timezone === "UTC+7" &&
      env5.elements.get("main").innerHTML.includes("Новосибирск, Бангкок (UTC+7)"),
      "expected picking arbitrary UTC+7 zone to persist cleanly"
    );
    clickAction(env5, { a: "tc-tz-pick", v: "UTC+3" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-slot-toggle", hour: "13:00" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes('data-a="tc-slot-toggle" data-hour="13:00" aria-pressed="true"'),
      "expected tc-slot-toggle inside search profile editor to toggle 13:00 slot"
    );
    clickAction(env5, { a: "tc-slot-toggle", hour: "00:00" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-slot-toggle", hour: "23:00" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes('data-a="tc-slot-toggle" data-hour="00:00" aria-pressed="true"') &&
      env5.elements.get("main").innerHTML.includes('data-a="tc-slot-toggle" data-hour="23:00" aria-pressed="true"'),
      "expected tc-slot-toggle to toggle midnight 00:00 and late 23:00 slots"
    );
    clickAction(env5, { a: "tc-slot-toggle", hour: "00:00" });
    clickAction(env5, { a: "tc-slot-toggle", hour: "23:00" });
    await flushMicrotasks(1);
    const savedSlotsBeforeBulk = JSON.parse(JSON.stringify(globalThis.EGE._tutorCab.tState().searchProfiles.find((sp) => sp.id === "tut-srv-main").slots || {}));
    clickAction(env5, { a: "tc-slot-bulk", mode: "week-all" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes("Свободные окна (168)"),
      "expected tc-slot-bulk week-all to open all 168 weekly slots in one click"
    );
    clickAction(env5, { a: "tc-slot-bulk", mode: "week-clear" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes("Свободные окна (0)"),
      "expected tc-slot-bulk week-clear to clear all weekly slots in one click"
    );
    clickAction(env5, { a: "tc-day", dow: "1" });
    clickAction(env5, { a: "tc-slot-bulk", mode: "day-evening" });
    clickAction(env5, { a: "tc-slot-bulk", mode: "copy-weekdays" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes("Свободные окна (25)"),
      "expected day-evening + copy-weekdays from Monday to open 25 evening slots across Пн–Пт"
    );
    clickAction(env5, { a: "tc-day", dow: "6" });
    // Restore original slots before downstream tests
    globalThis.EGE._tutorCab.tState().searchProfiles.find((sp) => sp.id === "tut-srv-main").slots = savedSlotsBeforeBulk;
    clickAction(env5, { a: "tc-slot-toggle", hour: "13:00" });
    clickAction(env5, { a: "tc-slot-toggle", hour: "13:00" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-messenger-unlink", ch: "telegram" });
    await flushMicrotasks(1);
    const tgUnlinkedHtml = env5.elements.get("main").innerHTML;
    assert(
      globalThis.EGE._tutorCab.tState().account.telegram === "" &&
      tgUnlinkedHtml.includes("Привязать Telegram") &&
      tgUnlinkedHtml.includes('data-a="tc-messenger-open" data-ch="telegram"'),
      "expected unlinking Telegram in tutor profile to clear handle and restore Привязать Telegram button"
    );
    clickAction(env5, { a: "tc-messenger-open", ch: "telegram" });
    await flushMicrotasks(1);
    const tgOpenHtml = env5.elements.get("main").innerHTML;
    assert(
      tgOpenHtml.includes('id="tc-hh-tg"') && tgOpenHtml.includes("stu-link-inline"),
      "expected tc-messenger-open to expand inline input for Telegram"
    );
    EGE.views.tutorCabinet.handleInput({ dataset: { tc: "telegram" }, value: "@anna_ege" });
    clickAction(env5, { a: "tc-messenger-link", ch: "telegram" });
    await flushMicrotasks(1);
    const tgLinkedHtml = env5.elements.get("main").innerHTML;
    assert(
      globalThis.EGE._tutorCab.tState().account.telegram === "@anna_ege" &&
      tgLinkedHtml.includes("@anna_ege") &&
      !tgLinkedHtml.includes('id="tc-hh-tg"') &&
      env5.elements.get("toast").innerHTML.includes("Telegram"),
      "expected linking Telegram in tutor profile to persist handle and render compact linked row"
    );
    clickAction(env5, { a: "tc-bump", id: "tut-srv-main" });
    await flushMicrotasks(2);
    const bumpedProfHtml = env5.elements.get("main").innerHTML;
    const bumpCssText = readFileText("frontend/styles/marketplace.css");
    assert(
      bumpedProfHtml.includes("✓ Поднята ·") &&
      bumpedProfHtml.includes("data-tc-manual-countdown") &&
      !bumpedProfHtml.includes("btn soft sm tc-bump-manual-btn is-confirmed") &&
      bumpCssText.includes(".btn.tc-bump-manual-btn.is-confirmed:disabled") &&
      bumpCssText.includes("-webkit-text-fill-color") &&
      bumpCssText.includes("opacity: 1") &&
      bumpCssText.includes(".tc-bump-actions { display: flex; align-items: center; gap: 8px; flex-wrap: nowrap; }") &&
      bumpCssText.includes("border-radius: 0; background: transparent; min-width: 0;") &&
      bumpCssText.includes(".tc-prof-compact-foot") &&
      bumpCssText.includes(".tc-msgr-act.is-unlink") &&
      !bumpCssText.includes(".tc-sp-card.is-hidden {\n  opacity: .84; border-style: dashed;") &&
      env5.elements.get("toast").innerHTML.includes("Анкета поднята в топ"),
      "expected tc-bump on profile tab to enter legible high-contrast 4h cooldown state without .btn.soft override and polished profile CSS"
    );
    clickAction(env5, { a: "tc-bump", id: "tut-srv-main" });
    await flushMicrotasks(2);
    assert(env5.elements.get("toast").innerHTML.includes("Повторить можно через"), "expected immediate second manual bump within 4h to show cooldown message");
    clickAction(env5, { a: "tc-subj-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-subj-pick", v: "chem" });
    clickAction(env5, { a: "tc-tz-pick", v: "UTC+3" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "tc-guarantee-set", v: "0" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("На анкете будет серый статус «Без бесплатного 1-го»"), "expected tc-guarantee-set=0 to show grey non-free 1st lesson status");
    clickAction(env5, { a: "tc-guarantee-set", v: "1" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("вернёт 100% оплаты из резерва СБП"), "expected tc-guarantee-set=1 to restore 1st lesson refund guarantee");
    clickAction(env5, { a: "tc-preview-toggle" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Живой вид вашей карточки для учеников") && env5.elements.get("main").innerHTML.includes("Без фото") && env5.elements.get("main").innerHTML.includes("Москва, Стамбул (UTC+3)"), "expected live tutor card preview with Без фото and Москва, Стамбул (UTC+3)");
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-profile" }, elements: { name: { value: "Анна Соколова" }, headline: { value: "Эксперт ЕГЭ · СФУ" }, subject: { value: "bio" }, badge0: { value: "Эксперт жюри ВсОШ" }, badge1: { value: "К.б.н. · автор задач" }, customSkills: { value: "ФИПИ 2027, №28 Генетика" } } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    const publishedTutor = globalThis.EGE.tutors.LIST.find((t) => t.id === "tut-srv-main");
    assert(env5.elements.get("main").innerHTML.includes("Опубликована для учеников") && publishedTutor && publishedTutor.name === "Анна Соколова" && publishedTutor.city === "Москва" && publishedTutor.timezone === "UTC+3" && publishedTutor.subjects.includes("chem") && Array.isArray(publishedTutor.customBadges) && publishedTutor.customBadges.length === 2, "expected submitted profile to publish city/UTC, multi-subject & up to 2 custom badges live into EGE.tutors.LIST");
    // Возвращаем часовой пояс Якутск UTC+9 для дальнейших календарных проверок UTC+9
    clickAction(env5, { a: "tc-tz-pick", v: "UTC+9" });
    await flushMicrotasks(2);

    // Разделение личного аккаунта и множественных поисковых профилей в #tutor-profile
    const splitProfHtml = env5.elements.get("main").innerHTML;
    assert(
      splitProfHtml.includes('id="tc-account-section"') &&
      !splitProfHtml.includes('data-a="tc-city-pick"') &&
      !splitProfHtml.includes("Выбор города") &&
      splitProfHtml.includes("Часовой пояс (UTC)") &&
      splitProfHtml.includes('id="tc-timezone"') &&
      !splitProfHtml.includes("АККАУНТ ПРЕПОДАВАТЕЛЯ") &&
      !splitProfHtml.includes("Мой аккаунт") &&
      !splitProfHtml.includes("Личные данные, фото, город и мессенджеры едины") &&
      !splitProfHtml.includes('class="card pad stack tc-account-section"') &&
      splitProfHtml.includes('class="stack tc-account-section"') &&
      splitProfHtml.includes('id="tc-search-profiles-section"') &&
      !splitProfHtml.includes('id="tc-students-history"') &&
      !splitProfHtml.includes("История учеников") &&
      !splitProfHtml.includes('data-a="tc-account-save"') &&
      splitProfHtml.includes('data-a="tc-sp-new"') &&
      splitProfHtml.includes('<textarea class="textarea tc-field-wrap" id="tc-hh-headline"') &&
      splitProfHtml.includes('<textarea class="textarea tc-field-wrap" id="tc-hh-edu"') &&
      splitProfHtml.includes('<textarea class="textarea tc-field-wrap" id="tc-hh-skills"'),
      "expected separated Account (#tc-account-section) and Search Profiles (#tc-search-profiles-section) UI with wrapping multiline fields for headline, education, and skills"
    );
    clickAction(env5, { a: "tc-account-edit-cancel" });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes('id="tc-account-edit-form"'),
      "expected clicking tc-account-edit-cancel to collapse #tc-account-edit-form"
    );
    clickAction(env5, { a: "tc-sp-new" });
    await flushMicrotasks(2);
    const newDraftHtml = env5.elements.get("main").innerHTML;
    assert(
      newDraftHtml.includes("Новый профиль для поиска") &&
      newDraftHtml.includes('data-a="tc-sp-cancel-new"') &&
      !newDraftHtml.includes("tc-autobump-card") &&
      newDraftHtml.includes("Свободные окна (0)") &&
      newDraftHtml.includes('data-a="tc-slot-toggle" data-hour="13:00" aria-pressed="false"'),
      "expected tc-sp-new to open new search profile draft editor without autobump card and with isolated empty Свободные окна (0)"
    );
    clickAction(env5, { a: "tc-day", dow: "2" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-slot-toggle", hour: "17:00" });
    await flushMicrotasks(1);
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-profile" }, elements: { headline: { value: "Химия ЕГЭ · 90+ баллов" }, subject: { value: "chem" }, badge0: { value: "К.х.н." }, badge1: { value: "" }, customSkills: { value: "Органика, задача №34" } } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    const spListState = globalThis.EGE._tutorCab.tState().searchProfiles;
    const spSecondObj = spListState.find((sp) => sp.id !== "tut-srv-main");
    const mktTutor1 = globalThis.EGE.tutors.LIST.find((t) => t.id === "tut-srv-main");
    const mktTutor2 = spSecondObj ? globalThis.EGE.tutors.LIST.find((t) => t.id === spSecondObj.id) : null;
    assert(
      spListState.length === 2 &&
      spSecondObj &&
      spSecondObj.slots &&
      (spSecondObj.slots["2"] || []).includes("17:00") &&
      !(spSecondObj.slots["6"] || []).includes("13:00") &&
      env5.elements.get("main").innerHTML.includes("1 окно") &&
      mktTutor1 && mktTutor1.slots && (mktTutor1.slots[6] || []).includes("13:00") &&
      mktTutor2 && mktTutor2.slots && (mktTutor2.slots[2] || []).includes("17:00") &&
      !(mktTutor2.slots[6] || []).includes("13:00") &&
      spListState.every((sp) => globalThis.EGE.tutors.LIST.some((t) => t.id === sp.id)),
      "expected creating a 2nd search profile to keep independent slots per profile in cabinet state and EGE.tutors.LIST"
    );
    const spSecondId = spSecondObj.id;
    clickAction(env5, { a: "tc-sp-select", id: "tut-srv-main" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-day", dow: "6" });
    await flushMicrotasks(2);
    assert(
      env5.elements.get("main").innerHTML.includes('data-a="tc-slot-toggle" data-hour="13:00" aria-pressed="true"'),
      "expected switching back to first search profile to show its own 13:00 slot intact"
    );
    clickAction(env5, { a: "tc-sp-toggle-pub", id: spSecondId });
    await flushMicrotasks(8);
    assert(
      !globalThis.EGE.tutors.LIST.some((t) => t.id === spSecondId) &&
      env5.elements.get("main").innerHTML.includes("Скрыт"),
      "expected tc-sp-toggle-pub to hide 2nd profile from catalog while keeping it in tutor cabinet"
    );
    clickAction(env5, { a: "tc-sp-delete-ask", id: spSecondId });
    await flushMicrotasks(2);
    const spDelAskHtml = env5.elements.get("main").innerHTML;
    assert(
      spDelAskHtml.includes('data-a="tc-sp-delete-confirm"') &&
      spDelAskHtml.includes("Удалить профиль?") &&
      spDelAskHtml.includes('data-a="tc-sp-delete-cancel"'),
      "expected inline delete confirmation bar for search profile"
    );
    clickAction(env5, { a: "tc-sp-delete-confirm", id: spSecondId });
    await flushMicrotasks(8);
    assert(
      globalThis.EGE._tutorCab.tState().searchProfiles.length === 1 &&
      !globalThis.EGE.tutors.LIST.some((t) => t.id === spSecondId),
      "expected inline delete confirm to remove 2nd search profile cleanly"
    );
    clickAction(env5, { a: "tc-sp-close-edit" });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes('id="tc-sp-editor"') &&
      !env5.elements.get("main").innerHTML.includes('id="tc-sp-slots-box"'),
      "expected tc-sp-close-edit to collapse inline profile editor and slots cleanly"
    );

    // Переключатель «Календарь | Ученики» без лишних заголовков «Живое расписание» и «Календарь записанных учеников»
    const env5Dow = new Date(Date.now() + 9 * 3600000).getUTCDay();
    const isSunday = env5Dow === 0;
    clickAction(env5, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    if (isSunday) {
      const sunWeekHtml = env5.elements.get("main").innerHTML;
      assert(sunWeekHtml.includes("study-week-day-btn") && sunWeekHtml.includes("is-past"), "expected past weekdays before Sunday on current week to carry is-past grey class");
      clickAction(env5, { a: "tc-day", dow: "1" });
      await flushMicrotasks(2);
      assert(env5.elements.get("main").innerHTML.includes("Прошедший день") && env5.elements.get("main").innerHTML.includes("study-day-panel is-past-week"), "expected selecting Monday before today on current week to show Прошедший день grey view");
      clickAction(env5, { a: "tc-day", dow: "6" });
      await flushMicrotasks(2);
      clickAction(env5, { a: "tc-cal-week-step", delta: "1" });
      await flushMicrotasks(2);
    }
    const tcCalHtml = env5.elements.get("main").innerHTML;
    const calStripStart = tcCalHtml.indexOf('id="tc-week-strip"');
    const calOnlySlice = calStripStart >= 0 ? tcCalHtml.slice(calStripStart) : tcCalHtml;
    assert(
      tcCalHtml.includes('id="tc-students-mode-seg"') &&
      tcCalHtml.includes('data-a="tc-stu-view" data-v="calendar" aria-pressed="true"') &&
      tcCalHtml.includes('data-a="tc-stu-view" data-v="list" aria-pressed="false"') &&
      tcCalHtml.includes('id="tc-week-strip"') &&
      !tcCalHtml.includes('id="tc-students-table"') &&
      !tcCalHtml.includes("Мои ученики и автоуведомления") &&
      !tcCalHtml.includes("Живое расписание") &&
      !tcCalHtml.includes("Календарь записанных учеников") &&
      (calOnlySlice.match(/class="study-week-day-btn/g) || []).length === 7 &&
      calOnlySlice.includes('class="study-lesson-card"') &&
      calOnlySlice.includes("Алина С.") &&
      !calOnlySlice.includes("Тимур К.") &&
      !calOnlySlice.includes("Час закрыт для записи") &&
      !calOnlySlice.includes("cal-sync-card") &&
      calOnlySlice.includes('data-a="tc-cal-import-modal"') &&
      calOnlySlice.includes('data-a="tc-wa-panel-toggle"') &&
      calOnlySlice.includes("tc-connect-row") &&
      calOnlySlice.includes("tc-connect-btn") &&
      calOnlySlice.includes("<span>Подключиться</span>") &&
      !calOnlySlice.includes("Подключиться к Яндекс Телемосту") &&
      calOnlySlice.includes("is-icon-only") &&
      calOnlySlice.includes("Автоуведомление") &&
      calOnlySlice.includes('data-a="tc-lesson-lead-toggle"') &&
      !calOnlySlice.includes("Баллы:") &&
      !calOnlySlice.includes('data-a="tc-student-score"') &&
      !calOnlySlice.includes("+2 б.") &&
      !calOnlySlice.includes("+1 урок") &&
      calOnlySlice.includes('data-a="tc-student-drop-ask"') &&
      calOnlySlice.includes("Убрать ученика") &&
      !calOnlySlice.includes("tc-pay-chip") &&
      calOnlySlice.includes("tc-pay-box is-unpaid") &&
      calOnlySlice.includes("Не оплачено") &&
      calOnlySlice.includes('data-a="tc-pay-remind"') &&
      !calOnlySlice.includes("Отметить оплату") &&
      !calOnlySlice.includes('data-a="tc-pay-toggle"') &&
      calOnlySlice.includes('data-a="tc-cal-week-step" data-delta="-1"') &&
      calOnlySlice.includes('data-a="tc-cal-week-step" data-delta="1"') &&
      calOnlySlice.includes('data-week-swipe="tc"') &&
      !tcCalHtml.includes('class="card pad stack study-cal-card" id="tc-week-strip"') &&
      !calOnlySlice.includes('data-a="tc-bump"'),
      "expected unified unboxed Ученики calendar strip matching student calendar with week step arrows, swipe attribute, confirmed student cards, Telemost button, icon-only logos, automatic payment badge + notify button, auto-notify pills, and 7 day buttons"
    );
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "-1" });
      await flushMicrotasks(2);
    } else if (env5Dow !== 1) {
      assert(calOnlySlice.includes("study-week-day-btn") && calOnlySlice.includes("is-past"), "expected past weekdays before today on current week to carry is-past grey class");
      clickAction(env5, { a: "tc-day", dow: "1" });
      await flushMicrotasks(2);
      assert(env5.elements.get("main").innerHTML.includes("Прошедший день") && env5.elements.get("main").innerHTML.includes("study-day-panel is-past-week"), "expected selecting Monday before today on current week to show Прошедший день grey view");
      clickAction(env5, { a: "tc-day", dow: "6" });
      await flushMicrotasks(2);
    }
    clickAction(env5, { a: "tc-cal-week-step", delta: "-1" });
    await flushMicrotasks(2);
    const tcPastCalHtml = env5.elements.get("main").innerHTML;
    assert(
      tcPastCalHtml.includes("Прошлая неделя") &&
      tcPastCalHtml.includes("study-week-days is-past-week") &&
      tcPastCalHtml.includes("study-lesson-card is-past") &&
      tcPastCalHtml.includes("✓ Проведён") &&
      !tcPastCalHtml.includes("tc-connect-btn") &&
      !tcPastCalHtml.includes("Снять с расписания") &&
      !tcPastCalHtml.includes("Убрать ученика"),
      "expected stepping tutor calendar backward to render greyed Прошлая неделя with past lesson history and without live Telemost/cancel controls"
    );
    clickAction(env5, { a: "tc-cal-week-step", delta: "1" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Эта неделя") && !env5.elements.get("main").innerHTML.includes("study-week-days is-past-week"), "expected stepping forward to restore current week");
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "1" });
      await flushMicrotasks(2);
    }
    clickAction(env5, { a: "tc-cal-open-add", hour: "11:00" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("1% + 1% СБП") && env5.elements.get("main").innerHTML.includes('id="tc-add-fee-note"'), "expected manual booking form to advertise 1% + 1% SBP commission and live 98% payout note");
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-cal-add" }, elements: { studentName: { value: "Максим Р." }, hour: { value: "11:00" }, offerPrice: { value: "1300" }, note: { value: "Генетика №28" } } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const calAddedHtml = env5.elements.get("main").innerHTML;
    assert(
      calAddedHtml.includes("Максим Р.") &&
      calAddedHtml.includes("Генетика №28") &&
      calAddedHtml.includes("Свой ученик · 1% + 1% СБП") &&
      hasNum(calAddedHtml, "1 274 ₽") &&
      calAddedHtml.includes("tc-switch-track") &&
      calAddedHtml.includes('class="btn-msg is-wa is-hold-add"') &&
      calAddedHtml.includes('class="btn-msg is-tg is-disabled is-hold-add"') &&
      calAddedHtml.includes('class="btn-msg is-max is-disabled is-hold-add"'),
      "expected manually booked student with 1% + 1% SBP fee (98% = 1 274 ₽), sleek toggle switch, green WhatsApp and grey TG/MAX hold-to-add logos"
    );
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "-1" });
      await flushMicrotasks(2);
    }

    // Desktop Google Calendar недельный grid, фильтры источников, инспектор дня и переключатель «Неделя | Список»
    const gcalWeekHtml = env5.elements.get("main").innerHTML;
    assert(
      gcalWeekHtml.includes('id="tc-gcal-week"') &&
      gcalWeekHtml.includes("tc-gcal-topbar") &&
      gcalWeekHtml.includes("Сегодня") &&
      gcalWeekHtml.includes("tc-gcal-mini") &&
      gcalWeekHtml.includes('data-a="tc-gcal-filter"') &&
      (gcalWeekHtml.match(/class="tc-gcal-day-hd/g) || []).length === 7 &&
      gcalWeekHtml.includes("tc-gcal-ev is-student") &&
      !gcalWeekHtml.includes("Пары вуза и ИИ"),
      "expected Desktop Google Calendar week grid with 7 day columns, mini-month, source filters, and student events"
    );
    clickAction(env5, { a: "tc-gcal-select", dow: "1", evKey: "req:req-srv-3" });
    await flushMicrotasks(1);
    const gcalMonHtml = env5.elements.get("main").innerHTML;
    assert(
      !gcalMonHtml.includes("tc-gcal-shell is-mode-week has-inspector") &&
      gcalMonHtml.includes('id="tc-gcal-pop"') &&
      gcalMonHtml.includes('data-edit-key="req:req-srv-3"') &&
      gcalMonHtml.includes('value="Дарья В."') &&
      gcalMonHtml.includes('data-a="tc-cal-add-type" data-type="lesson"') &&
      gcalMonHtml.includes('data-a="tc-cal-add-type" data-type="event"') &&
      gcalMonHtml.includes('data-a="tc-cal-add-type" data-type="task"') &&
      gcalMonHtml.includes('data-a="tc-cal-req-del"'),
      "expected tc-gcal-select on Monday lesson to open edit popover #tc-gcal-pop pre-filled with Дарья В., all 3 tabs, and Delete button"
    );
    clickAction(env5, { a: "tc-cal-close-add" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-gcal-select", dow: "5", evKey: "uni:u-1", evTitle: "Базы данных", evLoc: "КФЕН · 301", startMin: "480", endMin: "570" });
    await flushMicrotasks(1);
    const gcalUniHtml = env5.elements.get("main").innerHTML;
    assert(
      !gcalUniHtml.includes("tc-gcal-shell is-mode-week has-inspector") &&
      gcalUniHtml.includes('id="tc-gcal-pop"') &&
      gcalUniHtml.includes('data-edit-key="uni:u-1"') &&
      gcalUniHtml.includes('value="Базы данных"') &&
      gcalUniHtml.includes('data-a="tc-uni-lesson-cancel"'),
      "expected tc-gcal-select on uni pair to open full #tc-gcal-pop edit popover with Cancel Pair button"
    );
    clickAction(env5, { a: "tc-cal-close-add" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-cal-open-add", dow: "2", hour: "14:00" });
    await flushMicrotasks(1);
    const gcalTueAddHtml = env5.elements.get("main").innerHTML;
    assert(
      gcalTueAddHtml.includes('data-f="tc-cal-add"') &&
      gcalTueAddHtml.includes("(Вт,"),
      "expected clicking Tuesday 14:00 grid cell to open add-student modal pre-targeted to Tuesday"
    );
    clickAction(env5, { a: "tc-cal-close-add" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-day", dow: "6", inspect: "1" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes("tc-gcal-shell is-mode-week has-inspector") &&
      env5.elements.get("main").innerHTML.includes('data-gcal-resizer="1"') &&
      env5.elements.get("main").innerHTML.includes("tc-gcal-resizer-grip") &&
      env5.elements.get("main").innerHTML.includes("--gcal-inspector-w:340px"),
      "expected tc-day with inspect=1 to open Desktop side inspector with draggable .tc-gcal-resizer"
    );
    const makeMockClassList = (initial = []) => {
      const s = new Set(initial);
      return {
        add(c) { s.add(c); },
        remove(c) { s.delete(c); },
        contains(c) { return s.has(c); }
      };
    };
    const mockShellVars = {};
    const mockResizerEl = {
      dataset: { gcalResizer: "1", gcalCloseAction: "tc-gcal-inspector-close" },
      attrs: {},
      classList: makeMockClassList(["tc-gcal-resizer"]),
      setAttribute(k, v) { this.attrs[k] = String(v); },
      closest(sel) {
        if (sel === '[data-gcal-resizer="1"]') return this;
        if (sel === ".tc-gcal-shell.has-inspector") return mockShellEl;
        return null;
      }
    };
    const mockShellEl = {
      classList: makeMockClassList(["tc-gcal-shell", "is-mode-week", "has-inspector"]),
      style: {
        setProperty(k, v) { mockShellVars[k] = String(v); }
      },
      getBoundingClientRect() { return { left: 0, right: 1000, width: 1000, height: 700 }; },
      querySelector(sel) { return sel === '[data-gcal-resizer="1"]' ? mockResizerEl : null; }
    };
    env5.emitDoc("pointerdown", { target: mockResizerEl, pointerType: "mouse", button: 0, pointerId: 91, clientX: 660, preventDefault() {}, stopPropagation() {} });
    env5.emitDoc("pointermove", { pointerType: "mouse", pointerId: 91, clientX: 520, preventDefault() {} });
    env5.emitDoc("pointerup", { pointerType: "mouse", pointerId: 91, clientX: 520 });
    assert(
      mockShellVars["--gcal-inspector-w"] === "480px" &&
      env5.lsMap["vektor-ege:gcal-inspector-w"] === "480",
      "expected dragging .tc-gcal-resizer left to widen inspector to 480px and persist in localStorage"
    );
    env5.emitDoc("dblclick", { target: mockResizerEl });
    assert(
      mockShellVars["--gcal-inspector-w"] === "340px" &&
      !env5.lsMap["vektor-ege:gcal-inspector-w"],
      "expected dblclick on .tc-gcal-resizer to reset inspector width to 340px"
    );
    env5.emitDoc("pointerdown", { target: mockResizerEl, pointerType: "mouse", button: 0, pointerId: 92, clientX: 660, preventDefault() {}, stopPropagation() {} });
    env5.emitDoc("pointermove", { pointerType: "mouse", pointerId: 92, clientX: 880, preventDefault() {} });
    assert(
      mockShellEl.classList.contains("is-inspector-will-collapse"),
      "expected dragging .tc-gcal-resizer strongly right (<190px) to enter collapse preview state"
    );
    env5.emitDoc("pointerup", { pointerType: "mouse", pointerId: 92, clientX: 880 });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes("has-inspector"),
      "expected releasing strong rightward drag on .tc-gcal-resizer to hide the inspector panel"
    );
    clickAction(env5, { a: "tc-day", dow: "6", inspect: "1" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-gcal-inspector-close" });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes("has-inspector"),
      "expected tc-gcal-inspector-close to collapse Desktop side inspector"
    );
    clickAction(env5, { a: "tc-gcal-filter", src: "students" });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes("tc-gcal-ev is-student"),
      "expected toggling Мои календари filter to hide student events on grid"
    );
    clickAction(env5, { a: "tc-gcal-filter", src: "students" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-gcal-view", v: "list" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes("tc-cal-mode-list"),
      "expected tc-gcal-view=list to switch to list layout"
    );
    clickAction(env5, { a: "tc-gcal-view", v: "week" });
    await flushMicrotasks(1);

    // 15-минутные интервалы (13:45–16:00), превью (Без названия) и Google Calendar Quick-Create popover
    clickAction(env5, { a: "tc-cal-open-add", dow: "5", hour: "13:45", endHour: "16:00" });
    await flushMicrotasks(1);
    const qtrAddHtml = env5.elements.get("main").innerHTML;
    assert(
      qtrAddHtml.includes('id="tc-gcal-draft-ev"') &&
      qtrAddHtml.includes("(Без названия)") &&
      qtrAddHtml.includes("13:45 – 16:00") &&
      qtrAddHtml.includes('id="tc-gcal-pop"') &&
      qtrAddHtml.includes("tc-gcal-pop is-side-") &&
      qtrAddHtml.includes("is-opening") &&
      /<button[^>]*tc-gcal-pop-close[^>]*>[\s\S]*?<svg/.test(qtrAddHtml) &&
      /tc-gcal-pop-ico is-video[^>]*>[\s\S]*?<svg/.test(qtrAddHtml) &&
      !qtrAddHtml.includes('href="https://telemost.yandex.ru/"') &&
      !qtrAddHtml.includes("Телемост") &&
      !qtrAddHtml.includes("vektor-tutor") &&
      qtrAddHtml.includes('value="13:45" selected') &&
      qtrAddHtml.includes('value="16:00" selected') &&
      qtrAddHtml.includes('data-gcal-resize="1"') &&
      qtrAddHtml.includes("tc-gcal-q-ticks"),
      "expected 15-minute snapped draft event (13:45 - 16:00), visible SVG icons, is-opening on initial open, and no Telemost button"
    );
    clickAction(env5, { a: "tc-cal-add-type", type: "event" });
    await flushMicrotasks(1);
    const evTabPopHtml = env5.elements.get("main").innerHTML;
    assert(
      evTabPopHtml.includes('id="tc-gcal-pop"') &&
      !evTabPopHtml.includes("is-opening"),
      "expected switching popover tab to Event not to replay is-opening animation"
    );
    clickAction(env5, { a: "tc-cal-add-type", type: "task" });
    await flushMicrotasks(1);
    assert(!env5.elements.get("main").innerHTML.includes("is-opening"), "expected switching popover tab to Task not to replay is-opening animation");
    clickAction(env5, { a: "tc-cal-add-type", type: "event" });
    await flushMicrotasks(1);
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "tc-cal-add" },
          elements: {
            title: { value: "Разбор пробника 15-мин" },
            hour: { value: "13:45" },
            endHour: { value: "16:00" },
            videoUrl: { value: "https://telemost.yandex.ru/j/demo-15" },
            location: { value: "КФЕН" },
            note: { value: "Проверка шага 15 мин" }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(2);
    const customEvHtml = env5.elements.get("main").innerHTML;
    assert(
      customEvHtml.includes("tc-gcal-ev is-custom") &&
      customEvHtml.includes("Разбор пробника 15-мин") &&
      customEvHtml.includes("13:45–16:00") &&
      !customEvHtml.includes('id="tc-gcal-pop"'),
      "expected submitting Google Calendar popover Event mode to create custom 15-min event card and close popover"
    );
    const evSeg = customEvHtml.split('data-ev-key="ev:').slice(1)[0] || "";
    const createdEvId = evSeg.split('"')[0];
    assert(Boolean(createdEvId), "expected created custom event to expose data-ev-key");
    assert(!customEvHtml.includes('data-gcal-ev-resize="1"') && !customEvHtml.includes("data-gcal-ev-resize-top"), "expected unselected tutor calendar event to hide bottom resize handle before click");
    clickAction(env5, { a: "tc-gcal-select", dow: "5", evKey: `ev:${createdEvId}` });
    await flushMicrotasks(1);
    const selectedCustomHtml = env5.elements.get("main").innerHTML;
    assert(
      selectedCustomHtml.includes('class="tc-gcal-ev is-custom') &&
      selectedCustomHtml.includes('data-gcal-ev-resize="1"') &&
      !selectedCustomHtml.includes("data-gcal-ev-resize-top") &&
      selectedCustomHtml.includes(`data-edit-key="ev:${createdEvId}"`) &&
      selectedCustomHtml.includes("Разбор пробника 15-мин"),
      "expected selecting tutor calendar event to show bottom-only resize handle and open edit popover pre-filled"
    );
    clickAction(env5, { a: "tc-cal-close-add" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-day", dow: "5", inspect: "1" });
    await flushMicrotasks(1);
    assert(
      typeof globalThis.EGE._tutorCab.updateGcalEventSchedule === "function" &&
      globalThis.EGE._tutorCab.updateGcalEventSchedule({ evKey: `ev:${createdEvId}`, fromDow: "5", dow: "5", startMin: 13 * 60 + 45, endMin: 17 * 60, mode: "resize" }),
      "expected tutor calendar bottom resize helper to update event end time"
    );
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("13:45–17:00"), "expected resized tutor custom event range 13:45–17:00");
    assert(
      globalThis.EGE._tutorCab.updateGcalEventSchedule({ evKey: `ev:${createdEvId}`, fromDow: "5", dow: "4", startMin: 10 * 60, endMin: 13 * 60 + 15, mode: "move" }),
      "expected tutor calendar drag-move helper to move custom event across days/times"
    );
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("10:00–13:15"), "expected moved tutor custom event range 10:00–13:15");
    assert(
      globalThis.EGE._tutorCab.updateGcalEventSchedule({ evKey: `ev:${createdEvId}`, fromDow: "4", dow: "4", startMin: 23 * 60, endMin: 25 * 60 + 30, mode: "move" }) &&
      globalThis.EGE._tutorCab.tState().calEvents.find((x) => x && x.id === createdEvId).endNextDay === true &&
      globalThis.EGE._tutorCab.tState().calEvents.find((x) => x && x.id === createdEvId).endTime === "01:30",
      "expected tutor calendar overnight update to persist endNextDay=true and 01:30 endTime"
    );
    await flushMicrotasks(1);
    const tcOverHtml = env5.elements.get("main").innerHTML;
    assert(
      tcOverHtml.includes("is-spans-next") &&
      tcOverHtml.includes("is-cont-from-prev") &&
      tcOverHtml.includes("23:00–01:30 (+1 д.)") &&
      tcOverHtml.includes("00:00–01:30"),
      "expected tutor overnight event to render split primary and continuation segments across midnight"
    );
    assert(
      globalThis.EGE._tutorCab.updateGcalEventSchedule({ evKey: "uni:les-db-join", fromDow: "3", dow: "4", dayIso: "2026-12-03", startMin: 15 * 60, endMin: 17 * 60, mode: "move" }) &&
      globalThis.EGE._tutorCab.tState().uniTimeOverrides["les-db-join"].startTime === "15:00" &&
      globalThis.EGE._tutorCab.tState().uniTimeOverrides["les-db-join"].dow === "4",
      "expected tutor calendar drag-move helper to persist university pair day and time override"
    );
    delete globalThis.EGE._tutorCab.tState().uniTimeOverrides["les-db-join"];
    globalThis.EGE._tutorCab.saveState();
    clickAction(env5, { a: "tc-cal-ev-del", id: createdEvId });
    await flushMicrotasks(1);
    assert(
      !env5.elements.get("main").innerHTML.includes("Разбор пробника 15-мин"),
      "expected deleting custom calendar event to remove it from grid and inspector"
    );
    clickAction(env5, { a: "tc-day", dow: "6" });
    await flushMicrotasks(1);
    const cal24Html = env5.elements.get("main").innerHTML;
    assert(
      (cal24Html.match(/class="tc-gcal-time-lbl/g) || []).length === 24 &&
      cal24Html.includes(">01:00<") &&
      cal24Html.includes(">23:00<") &&
      cal24Html.includes(">24:00<"),
      "expected 24-hour calendar grid with 01:00..24:00 labels"
    );
    const layFn = globalThis.EGE && globalThis.EGE._tutorCab && globalThis.EGE._tutorCab.layoutOverlapEvents;
    assert(typeof layFn === "function", "expected _tutorCab.layoutOverlapEvents helper to be exported");
    const staggered = layFn([
      { key: "ev1", startMin: 615, endMin: 705 },
      { key: "ev2", startMin: 660, endMin: 750 }
    ]);
    assert(
      staggered[0].key === "ev1" && staggered[0].leftPct === 0 && staggered[0].widthPct === 100 && !staggered[0].isOverlapFront &&
      staggered[1].key === "ev2" && staggered[1].leftPct === 7 && staggered[1].widthPct === 93 && staggered[1].isOverlapFront === true && staggered[1].zIndex > staggered[0].zIndex,
      "expected staggered overlapping calendar events to cascade with left indent and front z-index"
    );
    const sideBySide = layFn([
      { key: "s1", startMin: 660, endMin: 750 },
      { key: "s2", startMin: 660, endMin: 720 }
    ]);
    assert(
      sideBySide[0].widthPct === 50 && sideBySide[1].widthPct === 50 && sideBySide[0].leftPct === 0 && sideBySide[1].leftPct === 50,
      "expected simultaneous calendar events within 15 min to sit 50/50 side-by-side"
    );
    const done15m = layFn([
      { key: "done1", startMin: 210, endMin: 300, isTask: true, isDone: true },
      { key: "act1", startMin: 225, endMin: 315, isDone: false }
    ]);
    const done1Res = done15m.find((x) => x.key === "done1");
    const act1Res = done15m.find((x) => x.key === "act1");
    assert(
      done1Res && done1Res.leftPct === 0 && done1Res.widthPct === 100 && !done1Res.isOverlapFront &&
      act1Res && act1Res.leftPct === 7 && act1Res.widthPct === 93 && act1Res.isOverlapFront && act1Res.zIndex > done1Res.zIndex,
      "expected 15-min staggered active lesson to cascade cleanly in front of completed task instead of 50/50 split"
    );
    const doneSameMin = layFn([
      { key: "act2", startMin: 210, endMin: 300, isDone: false },
      { key: "done2", startMin: 210, endMin: 270, isTask: true, isDone: true }
    ]);
    const done2Res = doneSameMin.find((x) => x.key === "done2");
    const act2Res = doneSameMin.find((x) => x.key === "act2");
    assert(
      done2Res && done2Res.leftPct === 0 && done2Res.widthPct === 100 && !done2Res.isOverlapFront &&
      act2Res && act2Res.leftPct === 7 && act2Res.widthPct === 93 && act2Res.isOverlapFront && act2Res.zIndex > done2Res.zIndex,
      "expected active lesson starting at exact same time as completed task to layer in front with 93% width"
    );
    const stacked4 = layFn([
      { key: "ov1", startMin: 300, endMin: 420 },
      { key: "ov2", startMin: 315, endMin: 435 },
      { key: "ov3", startMin: 330, endMin: 450 },
      { key: "ov4", startMin: 360, endMin: 465 }
    ]);
    assert(
      stacked4.length === 4 &&
      stacked4[0].zIndex < stacked4[1].zIndex &&
      stacked4[1].zIndex < stacked4[2].zIndex &&
      stacked4[2].zIndex < stacked4[3].zIndex &&
      stacked4.every((item) => item.leftPct + item.widthPct <= 100.01),
      "expected 4 overlapping staggered events to keep monotonic zIndex and stay within 100% column width"
    );
    const gcalCss = readFileText("frontend/styles/marketplace.css");
    assert(
      /\.tc-gcal-head\s*\{[^}]*z-index:\s*30;/.test(gcalCss) &&
      /\.tc-gcal-body\s*\{[^}]*z-index:\s*1;[^}]*isolation:\s*isolate;/.test(gcalCss),
      "expected .tc-gcal-body to isolate stacking context (z-index: 1; isolation: isolate) below .tc-gcal-head (z-index: 30)"
    );
    env5.emitDoc("change", { target: { dataset: { tc: "timezone" }, value: "UTC+3", closest: (s) => (s === "[data-tc]" ? { dataset: { tc: "timezone" }, value: "UTC+3" } : null) } });
    await flushMicrotasks(2);
    const calUtc3Html = env5.elements.get("main").innerHTML;
    assert(
      calUtc3Html.includes("Алина С.") && calUtc3Html.includes("10:00"),
      "expected switching timezone from UTC+9 to UTC+3 to shift Alina lesson from 16:00 to 10:00"
    );
    env5.emitDoc("change", { target: { dataset: { tc: "timezone" }, value: "UTC+9", closest: (s) => (s === "[data-tc]" ? { dataset: { tc: "timezone" }, value: "UTC+9" } : null) } });
    await flushMicrotasks(2);
    const calUtc9Html = env5.elements.get("main").innerHTML;
    assert(
      calUtc9Html.includes("Алина С.") && calUtc9Html.includes("16:00"),
      "expected switching timezone back to UTC+9 to restore Alina lesson at 16:00"
    );

    // Вкладка преподавателя «Ученики ищут» (контр-цена ±50 ₽ tc-lead-step + tc-lead-offer, без tc-bump и без 3/7 колонок)
    clickAction(env5, { a: "go", v: "tutor-leads" });
    await flushMicrotasks(2);
    const tcLeadsHtml = env5.elements.get("main").innerHTML;
    assert(
      tcLeadsHtml.includes("Заявки учеников, которые ищут преподавателя") &&
      tcLeadsHtml.includes('id="tc-leads-table"') &&
      tcLeadsHtml.includes("bb-data-table") &&
      !tcLeadsHtml.includes('data-a="tc-leads-subj"') &&
      !tcLeadsHtml.includes('data-a="tc-bump"') &&
      !tcLeadsHtml.includes("3 колонки") &&
      !tcLeadsHtml.includes("7 колонок") &&
      tcLeadsHtml.includes('data-a="tc-leads-mode"') &&
      tcLeadsHtml.includes('data-a="tc-lead-step"') &&
      tcLeadsHtml.includes("Химия"),
      "expected clean student requests tab in Ученики ищут with tc-lead-step ±50 ₽ stepper and no bump/cols switch"
    );
    const mLeadOffer = /data-a="tc-lead-offer" data-id="([^"]+)"/.exec(tcLeadsHtml);
    assert(Boolean(mLeadOffer), "expected tc-lead-offer response CTA button on student lead row");
    clickAction(env5, { a: "tc-lead-step", id: mLeadOffer[1], step: "50" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "tc-lead-offer", id: mLeadOffer[1] });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("✓ Отклик "), "expected teacher counter-price response to mark student lead as responded");

    // Ученики: контакты + автоуведомления и «Убрать ученика» встроены в карточки календаря и выдвижную панель (без баллов и без #tc-students-table)
    clickAction(env5, { a: "go", v: "tutor-students" });
    await flushMicrotasks(2);
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "1" });
      await flushMicrotasks(2);
    }
    const tcStudentsHtml = env5.elements.get("main").innerHTML;
    assert(
      !tcStudentsHtml.includes('id="tc-students-table"') &&
      !tcStudentsHtml.includes("bb-data-table") &&
      !tcStudentsHtml.includes('data-a="tc-bump"') &&
      !tcStudentsHtml.includes("3 колонки") &&
      !tcStudentsHtml.includes("7 колонок") &&
      !tcStudentsHtml.includes("Баллы:") &&
      !tcStudentsHtml.includes("+2 б.") &&
      tcStudentsHtml.includes("+7 (914) 210-05-21") &&
      tcStudentsHtml.includes("@alina_srv") &&
      tcStudentsHtml.includes('data-tc-student="telegram"') &&
      tcStudentsHtml.includes('data-a="tc-student-autochannel"') &&
      tcStudentsHtml.includes('data-a="tc-student-drop-ask"') &&
      tcStudentsHtml.includes("Напомнить (Суббота, 16:00)"),
      "expected Мои ученики features embedded in calendar cards without student score box or #tc-students-table"
    );
    clickAction(env5, { a: "tc-wa-panel-toggle" });
    await flushMicrotasks(2);
    const tcStudentsWithWa = env5.elements.get("main").innerHTML;
    assert(
      tcStudentsWithWa.includes('data-a="tc-wa-channel"') &&
      tcStudentsWithWa.includes("tc-wa-global-toggle") &&
      tcStudentsWithWa.includes("Тест в WhatsApp"),
      "expected inline auto-notifications panel to open inside Ученики with channels, global toggle, and WA test link"
    );
    assert(
      globalThis.EGE.tutors.formatPhoneMask("79142100511") === "+7 (914) 210-05-11" &&
      globalThis.EGE.tutors.formatPhoneMask("89142100511") === "+7 (914) 210-05-11" &&
      globalThis.EGE.tutors.formatTelegramContact("alina_bio") === "@alina_bio" &&
      globalThis.EGE.tutors.formatTelegramContact("79142100511") === "+7 (914) 210-05-11" &&
      globalThis.EGE.tutors.telegramUrl({ telegram: "+7 (914) 210-05-12", name: "Дарья" }, "Hi").includes("https://t.me/+79142100512") &&
      globalThis.EGE.tutors.telegramUrl({ telegram: "@alina_bio", name: "Алина" }, "Hi").includes("https://t.me/alina_bio"),
      "expected formatPhoneMask, formatTelegramContact, and telegramUrl phone/login support"
    );
    const fakePhoneEl = { value: "89142100999", dataset: { tcStudent: "whatsapp", id: "srv-stu-501" } };
    const fakeTgEl = { value: "timur_ege", dataset: { tcStudent: "telegram", id: "srv-stu-501" } };
    env5.emitDoc("input", { target: fakePhoneEl });
    env5.emitDoc("input", { target: fakeTgEl });
    assert(fakePhoneEl.value === "+7 (914) 210-09-99" && fakeTgEl.value === "@timur_ege", "expected live input formatting for student phone and Telegram handle");
    clickAction(env5, { a: "tc-student-autochannel", id: "srv-stu-501", ch: "max" });
    clickAction(env5, { a: "tc-wa-channel", ch: "tg" });
    clickAction(env5, { a: "tc-student-remind", id: "srv-stu-501" });
    clickAction(env5, { a: "tc-wa-lead", v: "1h" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="tc-wa-lead" data-v="1h"'), "expected WhatsApp reminder lead toggle without student score widgets");
    clickAction(env5, { a: "tc-student-drop-ask", id: "srv-stu-501" });
    await flushMicrotasks(1);
    const dropAskHtml = env5.elements.get("main").innerHTML;
    assert(
      dropAskHtml.includes('data-a="tc-student-drop-confirm"') &&
      dropAskHtml.includes('data-a="tc-student-drop-cancel"') &&
      dropAskHtml.includes("Убрать ученика? Занятия будут отменены."),
      "expected inline confirmation bar before dropping a student from schedule"
    );
    clickAction(env5, { a: "tc-student-drop-cancel" });
    await flushMicrotasks(1);
    assert(!env5.elements.get("main").innerHTML.includes('data-a="tc-student-drop-confirm"'), "expected cancel to dismiss drop-student confirm");
    const maxReq = globalThis.EGE._tutorCab.tState().requests.find((r) => r && r.studentName === "Максим Р.");
    assert(Boolean(maxReq), "expected manual booking for Максим Р. to exist before drop");
    clickAction(env5, { a: "tc-student-drop-confirm", id: maxReq.id, reqId: maxReq.id, name: "Максим Р." });
    await flushMicrotasks(2);
    assert(
      !env5.elements.get("main").innerHTML.includes("Максим Р.") &&
      env5.elements.get("toast").textContent.includes("Максим Р. убран"),
      "expected tc-student-drop-confirm to drop Максим Р. from schedule cleanly"
    );
    // Переключаемся во второй режим «Ученики»: Текущие / Бывшие, только ученик + кнопка «Подробнее»
    clickAction(env5, { a: "tc-stu-view", v: "list" });
    await flushMicrotasks(2);
    const stuListHtml = env5.elements.get("main").innerHTML;
    assert(
      stuListHtml.includes('id="tc-students-list"') &&
      !stuListHtml.includes('id="tc-week-strip"') &&
      !stuListHtml.includes('id="tc-students-table"') &&
      stuListHtml.includes('data-a="tc-stu-scope" data-v="current" aria-pressed="true"') &&
      stuListHtml.includes('data-a="tc-stu-scope" data-v="past" aria-pressed="false"') &&
      stuListHtml.includes("Алина С.") &&
      stuListHtml.includes("Подробнее") &&
      !stuListHtml.includes("data-stu-detail=") &&
      !stuListHtml.includes("Баллы:") &&
      !stuListHtml.includes("Елена М."),
      "expected compact Ученики list showing only current students with Подробнее until clicked"
    );
    clickAction(env5, { a: "tc-stu-detail", id: "srv-stu-501" });
    await flushMicrotasks(1);
    const stuExpandedHtml = env5.elements.get("main").innerHTML;
    assert(
      stuExpandedHtml.includes('data-stu-detail="srv-stu-501"') &&
      stuExpandedHtml.includes("Текущий ученик") &&
      stuExpandedHtml.includes("Свернуть") &&
      stuExpandedHtml.includes("Убрать ученика") &&
      !stuExpandedHtml.includes("Баллы:"),
      "expected clicking Подробнее to expand student details without score widgets"
    );
    clickAction(env5, { a: "tc-stu-scope", v: "past" });
    await flushMicrotasks(1);
    const stuPastHtml = env5.elements.get("main").innerHTML;
    assert(
      stuPastHtml.includes('data-a="tc-stu-scope" data-v="past" aria-pressed="true"') &&
      stuPastHtml.includes("Елена М.") &&
      stuPastHtml.includes("Максим Р.") &&
      !stuPastHtml.includes("Алина С."),
      "expected Бывшие filter to list former demo student Елена М. and dropped Максим Р."
    );
    clickAction(env5, { a: "tc-stu-detail", id: "srv-stu-504" });
    await flushMicrotasks(1);
    const pastElenaHtml = env5.elements.get("main").innerHTML;
    assert(
      pastElenaHtml.includes("Бывший ученик") &&
      pastElenaHtml.includes('data-a="tc-stu-restore"') &&
      pastElenaHtml.includes('data-a="tc-stu-chat"') &&
      hasNum(pastElenaHtml, "20 304 ₽"),
      "expected expanding former student to show Бывший ученик status, earnings, chat button, and restore button"
    );
    clickAction(env5, { a: "tc-stu-scope", v: "current" });
    clickAction(env5, { a: "go", v: "tutor-students-list" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes('id="tc-students-list"') &&
      env5.elements.get("side-nav").innerHTML.includes("side-nav-more-btn is-active"),
      "expected opening Ученики to show directory and mark collapsed Ещё active"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-students-list" aria-current="page"'),
      "expected expanded Ещё in desktop sidebar to mark Ученики active"
    );
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("main").innerHTML.includes('id="tc-week-strip"') &&
      env5.elements.get("side-nav").innerHTML.includes('data-v="tutor-calendar" aria-current="page"'),
      "expected clicking Календарь in desktop sidebar (tutor-calendar) to return to calendar view and mark Календарь active"
    );
    // Проверяем переход к переписке по клику на бывшего ученика и отсутствие «История учеников» в профиле
    clickAction(env5, { a: "tc-stu-chat", id: "srv-stu-504", name: "Елена М.", exam: "ЕГЭ · Биология", rate: "1200" });
    await flushMicrotasks(2);
    const reopenedChatHtml = env5.elements.get("main").innerHTML;
    assert(
      reopenedChatHtml.includes('id="comm-chat-workspace"') &&
      reopenedChatHtml.includes("Елена М.") &&
      reopenedChatHtml.includes("has-active-thread"),
      "expected clicking former student in Ученики → Бывшие to open direct chat thread for messaging again"
    );
    clickAction(env5, { a: "go", v: "tutor-profile" });
    await flushMicrotasks(2);
    const profNoHistHtml = env5.elements.get("main").innerHTML;
    assert(
      !profNoHistHtml.includes('id="tc-students-history"') &&
      !profNoHistHtml.includes("История учеников"),
      "expected История учеников to be removed from tutor profile"
    );
    clickAction(env5, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(1);
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "-1" });
      await flushMicrotasks(2);
    }

    // Проверка CSS правил: 4-иконочная сетка .tabbar (grid-auto-flow: column), скрытие .tabbar при body.is-kb-open, скругление .btn-msg и капсульная обводка .tc-bar-col
    const baseCss = readFileText("ux-ui/styles/base.css");
    const mktCss = readFileText("frontend/styles/marketplace.css");
    const taCss = readFileText("frontend/styles/teacher-agent.css");
    const taRailCss = readFileText("frontend/styles/teacher-agent-rail.css");
    assert(
      baseCss.includes("--r-pill: 999px;") &&
      baseCss.includes("grid-auto-flow: column") &&
      !baseCss.includes("repeat(5, minmax(0, 1fr))") &&
      baseCss.includes("body.is-kb-open .tabbar") &&
      !/body\.is-kb-open\s+\.tabbar\s*\{[^}]*opacity:\s*0/.test(baseCss) &&
      !baseCss.includes('.tabbar[data-tab-page="1"] .tab-btn { animation:') &&
      baseCss.includes('.tabbar[data-tab-anim="fwd"] .tab-btn') &&
      baseCss.includes('.tabbar[data-tab-anim="back"] .tab-btn') &&
      /body\.is-kb-open\s+\.shell:has\(#comm-chat-workspace,\s*#tc-comm-groups,\s*#tc-tg-shell\)\s*>\s*\.tabbar\s*\{[^}]*display:\s*grid/.test(mktCss) &&
      /body\.is-kb-open\s+\.shell:has\(#ta-workspace\)\s*>\s*\.tabbar\s*\{[^}]*display:\s*grid/.test(taCss) &&
      taCss.includes("#ta-workspace #ta-send-btn") &&
      taCss.includes("#ta-workspace .ta-ag-composer.has-content #ta-send-btn") &&
      taCss.includes(".ta-ag-composer:not(.is-mobile-expanded):not(:focus-within)") &&
      taCss.includes(".ta-ag-composer.is-mobile-expanded") &&
      taCss.includes("#ta-cmd-hint-slot:empty") &&
      taCss.includes(':root:not([data-theme="light"]) .ta-msg.is-user') &&
      /\.ta-user-turn\s+\.ta-msg\.is-user\s*\{[^}]*align-self:\s*flex-end;[^}]*width:\s*fit-content;/.test(taCss) &&
      !/\.ta-user-turn\s+\.ta-msg\.is-user\s*\{[^}]*align-self:\s*stretch/.test(taCss) &&
      !taCss.includes("#ta-workspace .ta-ag-composer {") &&
      taRailCss.includes("#ta-workspace .ta-session-bar-right .ta-res-toggle-btn") &&
      /\.ta-open-chat\s*>\s*\.ta-session-bar\s*\{[^}]*border-bottom:\s*0;/.test(taRailCss) &&
      taRailCss.includes("display: none !important;") &&
      /@media\s*\(min-width:\s*900px\)\s*\{\s*:root\[data-theme="dark"\]\s+\.ta-workspace-body/.test(taRailCss) &&
      /\.ta-workspace-body:not\(\.is-collapsed\)\s+\.ta-rail-toggle-btn\s*\{[^}]*display:\s*none;/.test(taRailCss) &&
      /\.btn-msg\s*\{[^}]*border-radius:\s*999px;/.test(baseCss) &&
      !mktCss.includes(".tc-bar-col.is-active .tc-bar-track::after") &&
      /\.tc-bar-col\.is-active\s*\{[^}]*border-color:\s*var\(--accent\)/.test(mktCss) &&
      /\.tc-req-list\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)/.test(mktCss) &&
      /#tc-students-mode-seg\s*\{[^}]*display:\s*none;/.test(mktCss) &&
      /\.tc-gcal-pop-wrap\s*\{[^}]*position:\s*fixed/.test(mktCss) &&
      /\.tc-gcal-pop-inp\s*\{[^}]*flex:\s*0\s+0\s+auto/.test(mktCss) &&
      /\.tc-gcal-scroll\s*\{[^}]*calc\(100dvh\s*-\s*104px\)/.test(mktCss) &&
      /\.tc-tg-rail\s*\{[^}]*width:\s*92px;/.test(mktCss) &&
      /\.tc-tg-folder-lbl\s*\{[^}]*font-size:\s*10px;/.test(mktCss) &&
      !mktCss.includes(".tc-tg-menu-btn") &&
      !mktCss.includes(".tc-tg-drawer"),
      "expected fluid tabbar columns, 999px pill radius on .btn-msg, capsule outline on .tc-bar-col.is-active, desktop 2-column requests grid, and hidden #tc-students-mode-seg on desktop"
    );

    // Выплаты и статистика: За всё время / За последний месяц, только 3 KPI, финтех-кошелёк, 1-строчная цель и Подробнее для расчёта/истории
    clickAction(env5, { a: "go", v: "fees" });
    await flushMicrotasks(3);
    const tcPayoutsHtml = env5.elements.get("main").innerHTML;
    assert(
      !tcPayoutsHtml.includes("← В кабинет") &&
      !tcPayoutsHtml.includes("Финансы преподавателя") &&
      !tcPayoutsHtml.includes("Выплаты и статистика") &&
      tcPayoutsHtml.includes('data-a="tc-payout-scope" data-v="all" aria-pressed="true"') &&
      tcPayoutsHtml.includes('data-a="tc-payout-scope" data-v="month" aria-pressed="false"') &&
      tcPayoutsHtml.includes("tc-payout-summary") &&
      tcPayoutsHtml.includes("Ставка в анкете") &&
      tcPayoutsHtml.includes("Чистый доход (94%)") &&
      tcPayoutsHtml.includes("Проведено уроков") &&
      tcPayoutsHtml.includes("Всего заявок") &&
      !tcPayoutsHtml.includes("Новые заявки") &&
      !tcPayoutsHtml.slice(tcPayoutsHtml.indexOf("tc-payout-summary"), tcPayoutsHtml.indexOf("tc-wallet-card")).includes("Подтверждено") &&
      !tcPayoutsHtml.includes("Заработано за месяц") &&
      !tcPayoutsHtml.includes("Новый вывод") &&
      tcPayoutsHtml.includes("tc-wallet-card") &&
      tcPayoutsHtml.includes("tc-wallet-amount") &&
      tcPayoutsHtml.includes("tc-goal-row") &&
      tcPayoutsHtml.includes("40 тыс") &&
      tcPayoutsHtml.includes("90 тыс") &&
      tcPayoutsHtml.includes("Своя цель") &&
      !tcPayoutsHtml.includes("bid-fee-row") &&
      !tcPayoutsHtml.includes('id="tc-payout-history"') &&
      tcPayoutsHtml.includes(">Статистика</h2>") &&
      tcPayoutsHtml.includes(">Кошелёк</div>") &&
      !/преподавател/i.test(tcPayoutsHtml) &&
      tcPayoutsHtml.includes("tc-bar-chart is-lollipop") &&
      tcPayoutsHtml.includes("--bar-count:7") &&
      !tcPayoutsHtml.includes('data-a="tc-chart-style"') &&
      tcPayoutsHtml.includes("Цель дохода на месяц") &&
      !tcPayoutsHtml.includes('data-a="tc-bump"') &&
      !tcPayoutsHtml.includes("3 колонки") &&
      !tcPayoutsHtml.includes("7 колонок"),
      "expected redesigned Выплаты with all-time default scope, 3 KPIs, fintech wallet, 1-row goals, and collapsed fee/history details"
    );
    clickAction(env5, { a: "tc-fee-details-toggle" });
    await flushMicrotasks(1);
    const feeOpenHtml = env5.elements.get("main").innerHTML;
    assert(
      feeOpenHtml.includes("Вам на руки (94%)") &&
      !/преподавател/i.test(feeOpenHtml),
      "expected expanded Расчёт с урока to display Вам на руки (94%) with zero преподаватель mentions"
    );
    clickAction(env5, { a: "tc-fee-details-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-payout-scope", v: "month" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("за последний месяц") && env5.elements.get("main").innerHTML.includes('data-a="tc-payout-scope" data-v="month" aria-pressed="true"'), "expected tc-payout-scope=month to switch tiles to last month");
    clickAction(env5, { a: "tc-payout-scope", v: "all" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-payout-rate-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("tc-rate-edit-box") && env5.elements.get("main").innerHTML.includes('data-a="tc-rate-step"'), "expected clicking Ставка в анкете to expand inline rate editor");
    clickAction(env5, { a: "tc-payout-rate-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-goal-custom-toggle" });
    await flushMicrotasks(1);
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-goal-custom" }, elements: { goal: { value: "75000" } } }) }, preventDefault() {} });
    await flushMicrotasks(1);
    assert(hasNum(env5.elements.get("main").innerHTML, "75 000 ₽"), "expected custom goal form tc-goal-custom to update monthly goal");
    clickAction(env5, { a: "tc-fee-details-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "tc-history-details-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes("bid-fee-row") && env5.elements.get("main").innerHTML.includes('id="tc-payout-history"'), "expected Подробнее toggles to expand fee breakdown and payout history");
    clickAction(env5, { a: "tc-stats-period", v: "7d" });
    await flushMicrotasks(1);
    const tcStats7dHtml = env5.elements.get("main").innerHTML;
    const wMatch = tcStats7dHtml.match(/savings-gold-txt">([^<]+)<\/span><span class="tile-note">за 7 дней \/ график<\/span>/);
    clickAction(env5, { a: "tc-stats-period", v: "30d" });
    await flushMicrotasks(2);
    const tcStats30Html = env5.elements.get("main").innerHTML;
    const mMatch = tcStats30Html.match(/savings-gold-txt">([^<]+)<\/span><span class="tile-note">за 30 дней<\/span>/);
    assert(wMatch && mMatch && wMatch[1] !== mMatch[1], "expected 7d weekly forecast and 30d monthly forecast to show distinct amounts");
    if (globalThis.EGE.views && globalThis.EGE.views.teacherAgent && typeof globalThis.EGE.views.teacherAgent.getGroupsCatalog === "function") {
      const catGroups = globalThis.EGE.views.teacherAgent.getGroupsCatalog();
      const canonKeys = catGroups.map((g) => `${g.courseId}::${g.displayName}`);
      assert(new Set(canonKeys).size === canonKeys.length, "expected getGroupsCatalog to deduplicate alias group names within the same course");
    }
    assert(
      tcStats30Html.includes("за 30 дней") &&
      tcStats30Html.includes("tc-bar-chart is-lollipop is-scroll") &&
      tcStats30Html.includes("--bar-count:30") &&
      tcStats30Html.includes("Листайте влево и вправо") &&
      (tcStats30Html.match(/class="tc-bar-col"/g) || []).length === 30,
      "expected 30d period switch to render 30-day horizontally scrollable lollipop chart with 30 bars"
    );

    // Каталог /market фильтр городов: строго Якутск и Москва + Без фото (без дубля UTC+...)
    clickAction(env5, { a: "go", v: "market" });
    await flushMicrotasks(3);
    clickAction(env5, { a: "mkt-city", v: "Якутск" });
    await flushMicrotasks(2);
    const mktYakHtml = env5.elements.get("main").innerHTML;
    assert(mktYakHtml.includes("Якутск") && !mktYakHtml.includes("(UTC+9)") && mktYakHtml.includes("Без фото") && mktYakHtml.includes('data-k="city"'), "expected Якутск city filter chip and Без фото tutor avatar on /market without UTC suffix");
    clickAction(env5, { a: "mkt-city", v: "Москва" });
    await flushMicrotasks(2);
    const mktMskHtml = env5.elements.get("main").innerHTML;
    assert(mktMskHtml.includes("Москва") && !mktMskHtml.includes("Москва (UTC+3)"), "expected clean Москва tutors without (UTC+3) dupe when filtered to Москва");
    clickAction(env5, { a: "mkt-reset" });
    await flushMicrotasks(2);

    // Проверка /brandbook: наличие интерактивного мультивыбора (.hh-multi), виджета баланса, Тренд-кривой и Круговой диаграммы + 4 новых раздела + универсальная таблица + вывод средств преподавателя
    clickAction(env5, { a: "go", v: "brandbook" });
    await flushMicrotasks(3);
    const bbHtml1 = env5.elements.get("main").innerHTML;
    assert(bbHtml1.includes("bb-demo-multi") && bbHtml1.includes("top-bal-wrap") && !bbHtml1.includes("Препод · ЕГЭ"), "expected Brandbook to showcase interactive hh-multi and balance pill with full Преподаватель label");
    assert(bbHtml1.includes('class="tc-combo-line"') && bbHtml1.includes('stroke-linecap="butt"') && bbHtml1.includes("bb-donut-outer-ring") && !bbHtml1.includes("5%:"), "expected smooth .tc-combo-line path, crisp stroke-linecap=butt donut slices with outer indicator ring, and no 5%: substring");
    assert(
      bbHtml1.includes('id="bb-mask-trainer"') &&
      bbHtml1.includes('id="bb-payments"') &&
      bbHtml1.includes('id="bb-ege-timers"') &&
      bbHtml1.includes('id="bb-a11y"') &&
      bbHtml1.includes("bb-table-shell") &&
      bbHtml1.includes('data-label=') &&
      bbHtml1.includes('data-a="bb-tbl-confirm"'),
      "expected 4 new brandbook sections (#bb-mask-trainer, #bb-payments, #bb-ege-timers, #bb-a11y) and adaptive schema-driven table"
    );
    assert(globalThis.EGE && globalThis.EGE.charts && Array.isArray(globalThis.EGE.charts.CHART_STYLE_META) && globalThis.EGE.charts.CHART_STYLE_META.length === 6, "expected EGE.charts module with 6 DataViz variants");
    assert(typeof globalThis.EGE.charts.stickChartHTML === "function" && typeof globalThis.EGE.charts.lineChartHTML === "function" && typeof globalThis.EGE.charts.donutChartHTML === "function" && typeof globalThis.EGE.charts.dataTableHTML === "function" && globalThis.EGE.charts.TABLE_PRESETS && globalThis.EGE.charts.TABLE_PRESETS.payouts && globalThis.EGE.charts.TABLE_PRESETS.exams, "expected EGE.charts DataViz + TABLE_PRESETS + DataTable builders");
    assert(globalThis.EGE.kit && globalThis.EGE.kit.stickChartHTML === globalThis.EGE.charts.stickChartHTML && globalThis.EGE.kit.TABLE_PRESETS === globalThis.EGE.charts.TABLE_PRESETS, "expected EGE.kit to re-export canonical EGE.charts helpers and TABLE_PRESETS without duplication");

    // Универсальная schema-driven таблица: кастомная схема + cardWrap:false + подтверждение строки
    const customTblHtml = globalThis.EGE.charts.dataTableHTML({
      id: "custom-smoke-tbl",
      cols: 3,
      cardWrap: false,
      showPresetSwitch: false,
      showColsSwitch: false,
      columns: [
        { key: "item", label: "Параметр" },
        { key: "val", label: "Значение", num: true },
        { key: "status", label: "Статус", render: (r, h) => h.statusHTML(r) }
      ],
      rows: [
        { id: "c-1", item: "Биология · Линия 28", val: "1 200 ₽", status: "pending", statusLabel: "Ждёт проверки" }
      ],
      confirmedIds: { "c-1": true },
      confirmAction: "custom-confirm"
    });
    assert(
      customTblHtml.includes("bb-table-shell") &&
      customTblHtml.includes("bb-data-table cols-3 is-adaptive") &&
      customTblHtml.includes('data-label="Параметр"') &&
      customTblHtml.includes("Подтверждено ✓") &&
      customTblHtml.includes('data-a="custom-confirm"') &&
      !customTblHtml.includes("bb-data-table-card"),
      "expected custom schema dataTableHTML with cardWrap=false, data-label attributes, custom confirmAction, and confirmed row state"
    );

    // Переключение пресетов таблицы и подтверждение строки в /brandbook
    clickAction(env5, { a: "bb-tbl-preset", preset: "students", v: "students" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Трекер учеников · Табличный реестр"), "expected bb-tbl-preset=students to switch table preset to students");
    clickAction(env5, { a: "bb-tbl-preset", preset: "admin", v: "admin" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Реестр анкет, выплат НПД и событий аутбокса"), "expected bb-tbl-preset=admin to switch table preset to admin");
    clickAction(env5, { a: "bb-tbl-preset", preset: "payouts", v: "payouts" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("88412-НПД") && env5.elements.get("main").innerHTML.includes("СБП · Т-Банк"), "expected bb-tbl-preset=payouts to switch table preset to payouts");
    clickAction(env5, { a: "bb-tbl-preset", preset: "exams", v: "exams" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Вариант № 12 · Генетика"), "expected bb-tbl-preset=exams to switch table preset to exams");
    clickAction(env5, { a: "bb-tbl-preset", preset: "requests", v: "requests" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "bb-tbl-confirm", id: "tbl-4" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="bb-tbl-confirm" data-id="tbl-4">Сбросить</button>'), "expected bb-tbl-confirm on tbl-4 to confirm row and flip button to Сбросить");

    // Стресс-тест колонок таблицы (1 и 15 колонок) и multiLineChartHTML (20 линий × 30 точек) в /brandbook
    clickAction(env5, { a: "bb-tbl-cols", cols: "1", v: "1" });
    await flushMicrotasks(2);
    const bbCols1Html = env5.elements.get("main").innerHTML;
    assert(bbCols1Html.includes("cols-1") && bbCols1Html.includes("is-single-col"), "expected bb-tbl-cols=1 in /brandbook to render cols-1 single-column card layout");
    clickAction(env5, { a: "bb-tbl-cols", cols: "15", v: "15" });
    await flushMicrotasks(2);
    const bbCols15Html = env5.elements.get("main").innerHTML;
    assert(bbCols15Html.includes("cols-15") && bbCols15Html.includes("is-wide-cols") && bbCols15Html.includes("bb-tbl-wide-bar"), "expected bb-tbl-cols=15 in /brandbook to render cols-15 wide table with scroll helper bar");
    clickAction(env5, { a: "bb-tbl-cols", cols: "5", v: "5" });
    await flushMicrotasks(1);

    assert(typeof globalThis.EGE.charts.multiLineChartHTML === "function" && typeof globalThis.EGE.charts.buildMultiSeriesDemo === "function", "expected multiLineChartHTML and buildMultiSeriesDemo in EGE.charts");
    const direct20x30 = globalThis.EGE.charts.multiLineChartHTML({
      linesCount: 20,
      pointsCount: 30,
      dataset: "gmv",
      series: globalThis.EGE.charts.buildMultiSeriesDemo(20, 30, "gmv")
    });
    assert((direct20x30.match(/class="bb-line-path"/g) || []).length === 20 && !direct20x30.includes("NaN"), "expected EGE.charts.multiLineChartHTML(20x30) to render 20 crisp line paths without NaN");
    clickAction(env5, { a: "bb-chart-lines", lines: "20", v: "20" });
    clickAction(env5, { a: "bb-chart-pts", pts: "30", v: "30" });
    await flushMicrotasks(2);
    const bb20x30Html = env5.elements.get("main").innerHTML;
    assert((bb20x30Html.match(/class="bb-line-path"/g) || []).length === 20 && !bb20x30Html.includes("NaN"), "expected /brandbook interactive 20-line x 30-point stress test to render 20 paths");
    clickAction(env5, { a: "bb-chart-lines", lines: "1", v: "1" });
    clickAction(env5, { a: "bb-chart-pts", pts: "7", v: "7" });
    await flushMicrotasks(1);

    // Секции #bb-admin-kit и #bb-arch-split в /brandbook: вкладки админ-стенда и dual-role таблицы
    assert(env5.elements.get("main").innerHTML.includes('id="bb-admin-kit"') && env5.elements.get("main").innerHTML.includes('id="bb-arch-split"'), "expected #bb-admin-kit and #bb-arch-split in /brandbook");
    clickAction(env5, { a: "bb-admin-tab", v: "payouts" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="bb-admin-tab" data-v="payouts" aria-pressed="true"'), "expected bb-admin-tab=payouts to activate payouts tab in #bb-admin-kit");
    clickAction(env5, { a: "bb-admin-tab", v: "moderation" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "bb-dual-role", v: "tutor" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Перспектива преподавателя · Мои ученики"), "expected bb-dual-role=tutor to switch #bb-arch-split perspective to tutor");
    clickAction(env5, { a: "bb-dual-role", v: "student" });
    await flushMicrotasks(1);

    // Подсайты брендбука (/brandbook/*), чистые превью Desktop/Mobile и контракты API
    clickAction(env5, { a: "bb-subsite", v: "hub" });
    await flushMicrotasks(2);
    const bbHubHtml = env5.elements.get("main").innerHTML;
    assert(bbHubHtml.includes('id="bb-device-showcase"') && bbHubHtml.includes('id="bb-hub-directory"') && !bbHubHtml.includes('id="bb-data-viz"'), "expected bb-subsite=hub to render device showcase and hub directory");

    clickAction(env5, { a: "bb-subsite", v: "home" });
    await flushMicrotasks(2);
    const bbHomeHtml = env5.elements.get("main").innerHTML;
    assert(bbHomeHtml.includes('id="bb-device-showcase"') && bbHomeHtml.includes('id="bb-hero-banner"') && bbHomeHtml.includes("Передовые ИИ-модели и репетиторы по твоей цене"), "expected bb-subsite=home to render device showcase, updated hero headline and hero showcase");
    clickAction(env5, { a: "bb-dev-view", v: "desktop" });
    await flushMicrotasks(2);
    const bbDesktopOnly = env5.elements.get("main").innerHTML;
    assert(bbDesktopOnly.includes('data-device="desktop"') && !bbDesktopOnly.includes('data-device="mobile"'), "expected bb-dev-view=desktop to show isolated desktop preview");
    clickAction(env5, { a: "bb-dev-view", v: "mobile" });
    await flushMicrotasks(2);
    const bbMobileOnly = env5.elements.get("main").innerHTML;
    assert(bbMobileOnly.includes('data-device="mobile"') && !bbMobileOnly.includes('data-device="desktop"'), "expected bb-dev-view=mobile to show isolated mobile preview");

    clickAction(env5, { a: "bb-subsite", v: "api" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('id="bb-api-contracts"') && env5.elements.get("main").innerHTML.includes("/api/admin/overview") && !env5.elements.get("main").innerHTML.includes('id="bb-data-viz"'), "expected bb-subsite=api to show API contracts portal");
    clickAction(env5, { a: "bb-api-group", v: "calendar" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("/api/calendar/{token}.ics") && !env5.elements.get("main").innerHTML.includes("/api/auth/login"), "expected bb-api-group=calendar to filter API endpoints");

    for (const sid of ["ui-kit", "dataviz", "admin", "data", "all"]) {
      clickAction(env5, { a: "bb-subsite", v: sid });
      await flushMicrotasks(2);
      assert(env5.elements.get("main").innerHTML.includes('data-bb-subsite="' + sid + '"'), "expected bb-subsite=" + sid + " active");
    }

    // Живой тренажёр масок контактов (#bb-mask-trainer)
    clickAction(env5, { a: "bb-mask-sample", phone: "89245553311", tg: "@sakha_tutor", max: "sakha_max" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("https://wa.me/79245553311") && env5.elements.get("main").innerHTML.includes("https://t.me/sakha_tutor") && env5.elements.get("main").innerHTML.includes("https://max.ru/sakha_max"), "expected bb-mask-sample to update wa.me, t.me and max.ru links");
    env5.emitDoc("input", { target: { id: "bb-mask-phone", value: "89140001122", dataset: {} } });
    env5.emitDoc("input", { target: { id: "bb-mask-tg", value: "@chem_ykt", dataset: {} } });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("https://wa.me/79140001122") && env5.elements.get("main").innerHTML.includes("https://t.me/chem_ykt"), "expected live input on #bb-mask-phone and #bb-mask-tg to reformat links immediately");

    // Эквайринг (#bb-payments), Shell-виджеты (#bb-ui-kit-shells), Data & Observability (#bb-telemetry-etl), ЕГЭ-2027 (#bb-ege-timers) и A11y (#bb-a11y)
    clickAction(env5, { a: "bb-pay-threshold", v: "repeat" });
    clickAction(env5, { a: "bb-pay-method", v: "tpay" });
    clickAction(env5, { a: "bb-pay-state", v: "captured" });
    await flushMicrotasks(2);
    const bbPayHtml = env5.elements.get("main").innerHTML;
    assert(
      bbPayHtml.includes("Повторное от 100 ₽") &&
      bbPayHtml.includes("Проведено · 94% / 5% + 1%") &&
      bbPayHtml.includes('id="bb-ui-kit-shells"') &&
      bbPayHtml.includes('id="bb-telemetry-etl"') &&
      bbPayHtml.includes("tutor-bal-dock is-inline-preview"),
      "expected #bb-payments, #bb-ui-kit-shells, #bb-telemetry-etl"
    );
    assert(
      ["topBalanceWidgetHTML", "tutorBalanceDockHTML", "walletSummaryBarHTML", "sideToastInnerHTML", "emptyStateHTML", "skeletonCardHTML", "pipelineStageCardHTML", "eventLogFeedHTML"].every((fn) => typeof globalThis.EGE.kit[fn] === "function"),
      "expected all 8 new EGE.kit widget/observability builders to be exported"
    );
    clickAction(env5, { a: "bb-shell-role", role: "student", v: "student" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Режим: Ученик") && env5.elements.get("main").innerHTML.includes("Текущий баланс ученика"), "expected bb-shell-role=student to switch shell widget previews to student mode");
    clickAction(env5, { a: "bb-shell-role", role: "tutor", v: "tutor" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Режим: Преподаватель") && env5.elements.get("main").innerHTML.includes("Доступно к выводу"), "expected bb-shell-role=tutor to switch shell widget previews back to tutor mode");
    clickAction(env5, { a: "bb-pipe-filter", v: "polars" });
    await flushMicrotasks(2);
    const bbPolarsHtml = env5.elements.get("main").innerHTML;
    assert(bbPolarsHtml.includes("Polars M4 Pro · Medallion ETL") && !bbPolarsHtml.includes("Airflow DAG · Orchestration"), "expected bb-pipe-filter=polars to filter pipeline cards and event log");
    clickAction(env5, { a: "bb-pipe-filter", v: "all" });
    await flushMicrotasks(2);
    const bbAllPipeHtml = env5.elements.get("main").innerHTML;
    assert(bbAllPipeHtml.includes("PostgreSQL 17 · OLTP + Outbox") && bbAllPipeHtml.includes("Grafana BI · Observability") && bbAllPipeHtml.includes("Kafka Clickstream"), "expected bb-pipe-filter=all to show all 5 Data & Observability stages");

    // UI Kit + Brandbook: realtimeStatusPillHTML & calendarSyncCardHTML (UTC+9 / UTC+3)
    assert(
      typeof globalThis.EGE.kit.realtimeStatusPillHTML === "function" &&
      typeof globalThis.EGE.kit.calendarSyncCardHTML === "function",
      "expected EGE.kit.realtimeStatusPillHTML and calendarSyncCardHTML to be exported"
    );
    const rtPillSse = globalThis.EGE.kit.realtimeStatusPillHTML({ mode: "sse", channelLabel: "tutor", unreadCount: 3, action: "demo-rt", actAttr: "data-act" });
    const rtPillWs = globalThis.EGE.kit.realtimeStatusPillHTML({ mode: "ws", channelLabel: "ws" });
    const rtPillLocal = globalThis.EGE.kit.realtimeStatusPillHTML({ mode: "local" });
    assert(
      rtPillSse.includes("rt-status-pill is-sse") && rtPillSse.includes("Live · SSE") && rtPillSse.includes("+3") && rtPillSse.includes('data-act="demo-rt"') &&
      rtPillWs.includes("rt-status-pill is-ws") && rtPillWs.includes("Live · WS") &&
      rtPillLocal.includes("rt-status-pill is-local") && rtPillLocal.includes("Табы · Офлайн"),
      "expected realtimeStatusPillHTML to support sse/ws/local modes, unread badge, and custom actAttr"
    );
    const calCardYkt = globalThis.EGE.kit.calendarSyncCardHTML({ timezone: "UTC+9", gcalConnected: true, eventCount: 3, busySlots: [{ dayLabel: "Сб", hour: "16:00", summary: "GCal" }], conflictsCount: 1 });
    const calCardMsk = globalThis.EGE.kit.calendarSyncCardHTML({ timezone: "UTC+3", gcalConnected: false, eventCount: 2, busySlots: [], conflictsCount: 0 });
    assert(
      calCardYkt.includes("cal-sync-card") && calCardYkt.includes("16:00 Якт") && calCardYkt.includes("calendar.google.com") && calCardYkt.includes(".ics") &&
      calCardMsk.includes("10:00 Мск"),
      "expected calendarSyncCardHTML to display timezone-aware 07:00 UTC conversion, .ics URL and Google Calendar links"
    );
    assert(
      env5.elements.get("main").innerHTML.includes("rt-status-pill is-sse") &&
      env5.elements.get("main").innerHTML.includes("cal-sync-card") &&
      env5.elements.get("main").innerHTML.includes("16:00 Якт"),
      "expected Brandbook #bb-ui-kit-shells and #bb-ege-timers to render realtimeStatusPillHTML and calendarSyncCardHTML"
    );
    clickAction(env5, { a: "bb-cal-tz", v: "UTC+3" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("10:00 Мск") && env5.elements.get("main").innerHTML.includes('data-act="bb-cal-tz"'), "expected bb-cal-tz=UTC+3 in Brandbook to switch sample preview to 10:00 Мск");
    clickAction(env5, { a: "bb-cal-tz", v: "UTC+9" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("16:00 Якт"), "expected bb-cal-tz=UTC+9 to restore 16:00 Якт preview");
    clickAction(env5, { a: "bb-essay-tab", idx: "1", v: "1" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes('data-a="bb-essay-tab" data-idx="1" data-v="1" aria-pressed="true"'), "expected bb-essay-tab to switch AI essay breakdown tab");
    clickAction(env5, { a: "bb-reduced-motion" });
    await flushMicrotasks(2);
    assert(env5.documentElement.classList.contains("reduced-motion") && env5.elements.get("main").innerHTML.includes("Reduced Motion: ВКЛ ✓"), "expected bb-reduced-motion to add html.reduced-motion class");
    clickAction(env5, { a: "bb-reduced-motion" });
    await flushMicrotasks(2);
    assert(!env5.documentElement.classList.contains("reduced-motion"), "expected second bb-reduced-motion click to disable html.reduced-motion");

    clickAction(env5, { a: "bb-multi-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("main").innerHTML.includes('class="hh-select hh-multi open"') && env5.elements.get("main").innerHTML.includes('aria-multiselectable="true"'), "expected bb-multi-toggle to open Brandbook multi-select dropdown");
    clickAction(env5, { a: "bb-multi-pick", v: "rus" });
    await flushMicrotasks(2);
    assert(env5.elements.get("main").innerHTML.includes("Русский язык"), "expected bb-multi-pick to select additional subject in Brandbook");

    // Преподаватель: баланс слева снизу в #side-balance-slot + справа сверху в мобильном слоте (#tutor-balance-dock всегда скрыт) + EGE.payments.createPayoutIntent + история выводов в /fees
    clickAction(env5, { a: "role-set", role: "tutor" });
    await flushMicrotasks(3);
    const wBefore = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const wBeforeLabel = wBefore.availableRub.toLocaleString("ru-RU") + " ₽";
    assert(
      globalThis.EGE.views.tutorCabinet.sideBalanceWidgetHTML() === globalThis.EGE.kit.sideTutorBalanceHTML({ availableRub: wBefore.availableRub, escrowRub: wBefore.escrowRub, action: "tc-payout-open", btnAction: "tc-fees-open", btnAriaLabel: "Выплаты" }) &&
      globalThis.EGE.views.tutorCabinet.desktopDockHTML() === globalThis.EGE.kit.tutorBalanceDockHTML({ availableRub: wBefore.availableRub, escrowRub: wBefore.escrowRub, action: "tc-payout-open" }) &&
      globalThis.EGE.views.tutorCabinet.mobileTopWidgetHTML() === globalThis.EGE.kit.topBalanceWidgetHTML({ role: "tutor", amountRub: wBefore.availableRub, pillAction: "tc-payout-open", btnAction: "tc-fees-open", btnAriaLabel: "Выплаты" }),
      "expected tutorCabinet sideBalanceWidgetHTML(), desktopDockHTML() and mobileTopWidgetHTML() to delegate cleanly to EGE.kit"
    );
    assert(
      wBefore.availableRub >= 5000 &&
      env5.elements.get("tutor-balance-dock").hidden === true &&
      hasNum(env5.elements.get("side-foot").innerHTML, wBeforeLabel) &&
      hasNum(env5.elements.get("top-balance-slot").innerHTML, wBeforeLabel),
      `expected teacher available balance (${wBeforeLabel}) in #side-balance-slot and topbar widget with #tutor-balance-dock hidden`
    );
    let payoutIntentPayload = null;
    globalThis.EGE.payments.setGatewayHandler((intent) => {
      if (intent && intent.type === "payout") payoutIntentPayload = intent;
      return intent;
    });
    clickAction(env5, { a: "tc-payout-open" });
    await flushMicrotasks(2);
    const payoutSbpHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      payoutSbpHtml.includes('<b id="tc-payout-title">Вывод средств</b>') &&
      !/преподавател/i.test(payoutSbpHtml) &&
      payoutSbpHtml.includes('data-f="tc-payout"') &&
      payoutSbpHtml.includes("bal-flat-sec") &&
      payoutSbpHtml.includes("ygo-pay-rail") &&
      payoutSbpHtml.includes("<b>СБП</b>") &&
      payoutSbpHtml.includes('viewBox="0 0 266 325"') &&
      payoutSbpHtml.includes("#4286C5") &&
      payoutSbpHtml.includes("#C72C54") &&
      payoutSbpHtml.includes("ygo-mir-svg") &&
      payoutSbpHtml.includes("bal-amount-box") &&
      payoutSbpHtml.includes("bal-submit-btn") &&
      !payoutSbpHtml.includes('data-a="tc-payout-chip"') &&
      payoutSbpHtml.includes(`value="${wBefore.availableRub}"`) &&
      payoutSbpHtml.includes("Чек самозанятого") &&
      payoutSbpHtml.includes('id="tc-payout-npd-chk"') &&
      payoutSbpHtml.includes('name="npdReceipt"') &&
      !payoutSbpHtml.includes('disabled aria-disabled="true"') &&
      payoutSbpHtml.includes('id="tc-payout-inn"') &&
      payoutSbpHtml.includes('data-a="tc-payout-check-inn"') &&
      payoutSbpHtml.includes("ФНС «Мой налог»"),
      "expected redesigned flat Yandex Go + exact SBP & MIR SVG payout modal with enabled Чек самозанятого (ФНС Мой налог) and INN input"
    );
    clickAction(env5, { a: "tc-payout-method", v: "card" });
    await flushMicrotasks(1);
    env5.emitDoc("input", { target: { dataset: { tcPayout: "card" }, id: "tc-payout-card", value: "2200 7004 8210 4419" } });
    clickAction(env5, { a: "tc-payout-method", v: "card" });
    await flushMicrotasks(1);
    const payoutCardHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      payoutCardHtml.includes('id="tc-payout-card"') &&
      payoutCardHtml.includes("ygo-bank-card") &&
      payoutCardHtml.includes("ygo-mir-svg") &&
      payoutCardHtml.includes("Т-Банк"),
      "expected switching payout method to card to render dark Yandex Go card box with MIR SVG and T-Bank detection"
    );
    clickAction(env5, { a: "tc-payout-method", v: "sbp" });
    env5.emitDoc("input", { target: { dataset: { tcPayout: "phone" }, value: "+7 (914) 210-05-99" } });
    env5.emitDoc("input", { target: { dataset: { tcPayout: "inn" }, value: "123" } });
    clickAction(env5, { a: "tc-payout-check-inn" });
    await flushMicrotasks(1);
    assert(env5.elements.get("modal-root").innerHTML.includes("tc-npd-status is-err"), "expected invalid 12-digit INN check to display inline error message");
    env5.emitDoc("input", { target: { dataset: { tcPayout: "inn" }, value: "500100732259" } });
    clickAction(env5, { a: "tc-payout-check-inn" });
    await flushMicrotasks(1);
    assert(env5.elements.get("modal-root").innerHTML.includes("tc-npd-status is-ok"), "expected valid 12-digit INN checksum check to show confirmation status");
    env5.emitDoc("input", { target: { dataset: { tcPayout: "amount" }, value: "5000" } });
    await flushMicrotasks(1);
    env5.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-payout" } }) }, preventDefault() {} });
    await flushMicrotasks(3);
    globalThis.EGE.payments.setGatewayHandler(null);
    assert(payoutIntentPayload && payoutIntentPayload.amount === 5000 && payoutIntentPayload.method === "sbp", "expected EGE.payments.createPayoutIntent gateway hook to receive 5000 RUB SBP payout payload");
    const wAfter = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const wAfterLabel = (wBefore.availableRub - 5000).toLocaleString("ru-RU") + " ₽";
    assert(!env5.elements.get("modal-root").innerHTML.trim() && env5.elements.get("toast").innerHTML.includes("Заявка на вывод оформлена"), "expected payout modal to close and show confirmation notification");
    assert(
      wAfter.availableRub === wBefore.availableRub - 5000 &&
      env5.elements.get("tutor-balance-dock").hidden === true &&
      hasNum(env5.elements.get("side-foot").innerHTML, wAfterLabel) &&
      hasNum(env5.elements.get("top-balance-slot").innerHTML, wAfterLabel),
      `expected teacher balance to deduct 5 000 ₽ immediately in sidebar and topbar (${wBeforeLabel} -> ${wAfterLabel})`
    );
    const topNotifsEl = env5.elements.get("top-notifs");
    const topNotifsCntEl = env5.elements.get("top-notifs-cnt");
    const countBeforeRemove = Number(topNotifsCntEl.textContent) || 0;
    assert(
      topNotifsCntEl.hidden === false &&
      countBeforeRemove >= 2 &&
      (topNotifsEl.classList.contains("is-ring-a") || topNotifsEl.classList.contains("is-ring-b")) &&
      (topNotifsCntEl.classList.contains("is-pop-a") || topNotifsCntEl.classList.contains("is-pop-b")),
      "expected simultaneous payout notifications to keep badge >= 2 and trigger ringing bell + popping counter animations"
    );
    clickAction(env5, { a: "notif-open" });
    await flushMicrotasks(1);
    const notifSheetHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      notifSheetHtml.includes('id="notif-modal-title"') &&
      notifSheetHtml.includes("Заявка на вывод оформлена") &&
      notifSheetHtml.includes("Уведомление об оплате отправлено") &&
      notifSheetHtml.includes("notif-inbox-item") &&
      notifSheetHtml.includes('data-notif-id="') &&
      notifSheetHtml.includes('data-a="notif-remove"') &&
      notifSheetHtml.includes('data-a="notif-clear"') &&
      notifSheetHtml.includes('data-a="notif-close"'),
      "expected clicking top bell button to open notifications sheet with real inbox items and close/remove controls"
    );
    const makeSwipeCard = (nid) => {
      const cls = new Set(["notif-inbox-item"]);
      return {
        dataset: { notifId: nid },
        offsetWidth: 320,
        style: { transform: "", opacity: "", transitionDelay: "" },
        classList: {
          add(c) { cls.add(c); },
          remove(c) { cls.delete(c); },
          contains(c) { return cls.has(c); }
        },
        closest(sel) { return sel && sel.includes(".notif-inbox-item") ? this : null; }
      };
    };
    const snapCard = makeSwipeCard("swipe-snap-noop");
    env5.emitDoc("touchstart", { target: snapCard, touches: [{ clientX: 180, clientY: 100 }] });
    env5.emitDoc("touchmove", { touches: [{ clientX: 205, clientY: 102 }], cancelable: true, preventDefault() {} });
    env5.emitDoc("touchend", {});
    assert(
      !snapCard.classList.contains("is-dismiss-left") &&
      !snapCard.classList.contains("is-dismiss-right") &&
      !snapCard.classList.contains("is-swiping") &&
      snapCard.style.transform === "",
      "expected short horizontal drag on notification card to snap back without dismissing"
    );
    const leftCard = makeSwipeCard("swipe-left-noop");
    env5.emitDoc("touchstart", { target: leftCard, touches: [{ clientX: 200, clientY: 100 }] });
    env5.emitDoc("touchmove", { touches: [{ clientX: 80, clientY: 103 }], cancelable: true, preventDefault() {} });
    assert(leftCard.classList.contains("is-swiping") && leftCard.style.transform === "translateX(-120px)", "expected horizontal touch swipe drag to track notification card");
    env5.emitDoc("touchend", {});
    assert(leftCard.classList.contains("is-dismiss-left") && !leftCard.classList.contains("is-swiping"), "expected left swipe release past threshold to add is-dismiss-left");
    const rightCard = makeSwipeCard("swipe-right-noop");
    env5.emitDoc("pointerdown", { target: rightCard, pointerType: "mouse", button: 0, pointerId: 7, clientX: 120, clientY: 100 });
    env5.emitDoc("pointermove", { pointerType: "mouse", pointerId: 7, clientX: 245, clientY: 104, cancelable: true, preventDefault() {} });
    env5.emitDoc("pointerup", { pointerType: "mouse", pointerId: 7, clientX: 245, clientY: 104 });
    assert(rightCard.classList.contains("is-dismiss-right") && !rightCard.classList.contains("is-swiping"), "expected right pointer swipe release past threshold to add is-dismiss-right");
    const mktCssText = readFileText("frontend/styles/marketplace.css");
    const appJsText = readFileText("frontend/app.js");
    assert(
      mktCssText.includes(".notif-inbox-item.is-dismiss-left") &&
      mktCssText.includes(".notif-inbox-item.is-dismiss-right") &&
      mktCssText.includes("touch-action: pan-y") &&
      appJsText.includes("clearAllNotifsAnimated") &&
      appJsText.includes("transitionDelay"),
      "expected swipe-dismiss CSS classes and staggered cascade clear animation hooks"
    );
    const firstNotifMatch = /data-a="notif-remove" data-id="([^"]+)"/.exec(notifSheetHtml);
    assert(firstNotifMatch, "expected notif-remove button with notification id");
    clickAction(env5, { a: "notif-remove", id: firstNotifMatch[1] });
    await flushMicrotasks(1);
    assert(
      Number(env5.elements.get("top-notifs-cnt").textContent) === countBeforeRemove - 1 &&
      !env5.elements.get("modal-root").innerHTML.includes(`data-notif-id="${firstNotifMatch[1]}"`),
      "expected notif-remove to delete individual notification and decrement bell counter"
    );
    clickAction(env5, { a: "notif-clear" });
    await flushMicrotasks(1);
    assert(
      env5.elements.get("modal-root").innerHTML.includes("Уведомлений пока нет") &&
      env5.elements.get("top-notifs-cnt").hidden === true &&
      env5.elements.get("side-notifs-cnt").hidden === true,
      "expected notif-clear to empty notifications inbox and hide unread bell badges"
    );
    clickAction(env5, { a: "notif-close" });
    await flushMicrotasks(1);
    assert(!env5.elements.get("modal-root").innerHTML.trim(), "expected notif-close to dismiss notifications modal");

    // Внесение средств на баланс преподавателя («Внести»)
    const wBeforeDeposit = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const stuBalBeforeDeposit = Number(JSON.parse(env5.lsMap["vektor-ege:market"] || "{}").balance || 0);
    clickAction(env5, { a: "tc-deposit-open" });
    await flushMicrotasks(1);
    const depositModalHtml = env5.elements.get("modal-root").innerHTML;
    assert(
      depositModalHtml.includes("Пополнение счёта") &&
      depositModalHtml.includes("Доступный баланс") &&
      depositModalHtml.includes("Сумма пополнения (от 100 ₽)") &&
      depositModalHtml.includes("Пополнить счёт на 1") &&
      !/преподавател/i.test(depositModalHtml) &&
      !depositModalHtml.includes("bal-refund-toggle"),
      "expected tc-deposit-open to render neutral Пополнение счёта modal without преподаватель mentions or student refund toggle"
    );
    env5.emitDoc("submit", {
      target: {
        closest: () => ({ dataset: { f: "bal-custom" }, elements: { amount: { value: "1500" } } })
      },
      preventDefault() {}
    });
    await flushMicrotasks(4);
    assert(env5.elements.get("modal-root").innerHTML.includes('data-a="bal-qr-sim"'), "expected tutor deposit bal-custom to open T-Bank QR sandbox screen");
    clickAction(env5, { a: "bal-qr-sim" });
    await flushMicrotasks(8);
    const wAfterDeposit = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const stuBalAfterDeposit = Number(JSON.parse(env5.lsMap["vektor-ege:market"] || "{}").balance || 0);
    const wAfterDepositLabel = (wBeforeDeposit.availableRub + 1500).toLocaleString("ru-RU") + " ₽";
    assert(
      wAfterDeposit.availableRub === wBeforeDeposit.availableRub + 1500 &&
      wAfterDeposit.depositedTotal === 1500 &&
      stuBalAfterDeposit === stuBalBeforeDeposit &&
      hasNum(env5.elements.get("side-foot").innerHTML, wAfterDepositLabel) &&
      hasNum(env5.elements.get("top-balance-slot").innerHTML, wAfterDepositLabel),
      "expected submitting tutor deposit to increment tutor balance by 1500 RUB without changing student balance"
    );
    clickAction(env5, { a: "tc-fees-open" });
    await flushMicrotasks(2);
    const feesWalletHtml = env5.elements.get("main").innerHTML;
    assert(
      feesWalletHtml.includes('data-a="tc-deposit-open"') &&
      feesWalletHtml.includes("Внести средства") &&
      feesWalletHtml.includes('data-a="tc-payout-open"') &&
      feesWalletHtml.includes("Вывести средства"),
      "expected /fees wallet card to include both Внести средства and Вывести средства buttons"
    );
    const depExtra = globalThis.EGE.views.tutorCabinet.recordDeposit({ amount: 300, method: "sbp" });
    assert(
      globalThis.EGE.views.tutorCabinet.getWalletSummary().availableRub === wAfterDeposit.availableRub + 300 &&
      typeof globalThis.EGE.views.tutorCabinet.rollbackDeposit === "function",
      "expected recordDeposit to expose depositId and rollbackDeposit helper"
    );
    const wRolledBack = globalThis.EGE.views.tutorCabinet.rollbackDeposit(depExtra.depositId, 300);
    assert(
      wRolledBack.availableRub === wAfterDeposit.availableRub &&
      wRolledBack.depositedTotal === 1500,
      "expected rollbackDeposit to cleanly revert an optimistic deposit"
    );
    clickAction(env5, { a: "go", v: "fees" });
    await flushMicrotasks(3);
    const tutorFeesHtml = env5.elements.get("main").innerHTML;
    assert(tutorFeesHtml.includes("История выводов средств") && tutorFeesHtml.includes('id="tc-payout-history"') && hasNum(tutorFeesHtml, "5 000 ₽"), "expected new 5 000 ₽ withdrawal row rendered inside История выводов средств on /fees");

    clickAction(env5, { a: "role-set", role: "student" });
    await flushMicrotasks(4);
    assert(env5.elements.get("main").innerHTML.includes("tc-tg-rail") && !env5.elements.get("main").innerHTML.includes("comm-head-seg") && env5.elements.get("tutor-balance-dock").hidden === true, "expected role-set back to student to return cleanly to Общение and hide teacher balance dock");

    // Realtime SSE/WS/BroadcastChannel клиент + Two-Way .ics / GCal UTC+9 / UTC+3 + live заявка /market -> кабинет репетитора
    assert(globalThis.EGE.realtime && typeof globalThis.EGE.realtime.publish === "function" && typeof globalThis.EGE.realtime.importIcs === "function", "expected window.EGE.realtime module to be loaded");
    const sampleIcs0700Z = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "BEGIN:VEVENT",
      "UID:test-0700z",
      "DTSTART:20261121T070000Z",
      "DTEND:20261121T080000Z",
      "SUMMARY:GCal 07:00 UTC Test",
      "END:VEVENT",
      "END:VCALENDAR"
    ].join("\r\n");
    const parsedYkt = globalThis.EGE.realtime.parseIcsBusySlots(sampleIcs0700Z, "UTC+9", { "6": ["16:00"] });
    const parsedMsk = globalThis.EGE.realtime.parseIcsBusySlots(sampleIcs0700Z, "UTC+3", {});
    assert(
      parsedYkt.busySlots.length === 1 && parsedYkt.busySlots[0].hour === "16:00" && parsedYkt.busySlots[0].day === "sat" &&
      parsedYkt.conflicts.length === 1 && parsedYkt.conflicts[0].key === "sat|16:00" &&
      parsedMsk.busySlots.length === 1 && parsedMsk.busySlots[0].hour === "10:00" && parsedMsk.busySlots[0].day === "sat",
      "expected parseIcsBusySlots to map 07:00Z to 16:00 in UTC+9 (Yakutsk), 10:00 in UTC+3 (Moscow), and detect { \"6\": [\"16:00\"] } open-slot conflict"
    );
    const calCardDowZero = globalThis.EGE.kit.calendarSyncCardHTML({
      timezone: "UTC+9",
      gcalConnected: true,
      eventCount: 1,
      busySlots: [{ uid: "u-sun", dow: 0, hour: "16:00", summary: "GCal Воскресенье" }],
      conflictsCount: 0
    });
    assert(calCardDowZero.includes("Вс · 16:00 · GCal Воскресенье"), "expected calendarSyncCardHTML to resolve dow:0 Sunday pill fallback without dayLabel");

    const pendingBeforeBid = globalThis.EGE.views.tutorCabinet.pendingCount();
    let seenBidEvent = null;
    const unsubRt = globalThis.EGE.realtime.onEvent((ev) => {
      if (ev && ev.eventType === "market.bid.created") seenBidEvent = ev;
    });
    const firstTutorId = (globalThis.EGE.tutors && globalThis.EGE.tutors.LIST && globalThis.EGE.tutors.LIST[0] && globalThis.EGE.tutors.LIST[0].id) || "tut-sokolova";
    clickAction(env5, { a: "go", v: "market" });
    await flushMicrotasks(3);
    clickAction(env5, { a: "book-open", id: firstTutorId, hour: "14:00" });
    await flushMicrotasks(2);
    clickAction(env5, { a: "book-submit" });
    await flushMicrotasks(3);
    unsubRt();
    assert(
      seenBidEvent && seenBidEvent.channel === "tutor" &&
      globalThis.EGE.views.tutorCabinet.pendingCount() === pendingBeforeBid + 1,
      "expected student book-submit to publish market.bid.created via EGE.realtime and increment tutorCabinet pendingCount live"
    );

    const ntfBeforeRt = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    await globalThis.EGE.realtime.publish({
      channel: "student",
      eventType: "admin.notice",
      title: "Важное объявление",
      message: "Продлите подписку вовремя",
      payload: { campaignId: "camp-smoke-1", buttonText: "Открыть", buttonUrl: "https://vektor-ege.ru/teacher-agent" }
    });
    await flushMicrotasks(2);
    const ntfAfterRt1 = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    const toastRtHtml = env5.elements.get("toast").innerHTML;
    await globalThis.EGE.realtime.publish({
      channel: "tutor",
      eventType: "admin.notice",
      title: "Важное объявление",
      message: "Продлите подписку вовремя",
      payload: { campaignId: "camp-smoke-1", buttonText: "Открыть", buttonUrl: "https://vektor-ege.ru/teacher-agent" }
    });
    await flushMicrotasks(2);
    const ntfAfterRt2 = Number(env5.elements.get("top-notifs-cnt").textContent) || 0;
    assert(
      ntfAfterRt1 === ntfBeforeRt + 1 &&
      ntfAfterRt2 === ntfAfterRt1 &&
      toastRtHtml.includes("Важное объявление") &&
      toastRtHtml.includes("Продлите подписку вовремя"),
      "expected realtime admin.notice to show side toast + inbox entry once and deduplicate by campaignId"
    );

    // Переключаемся в кабинет преподавателя и проверяем чистую шапку (без rt-status-pill) + чистый календарь + импорт .ics / Занято в GCal
    clickAction(env5, { a: "role-set", role: "tutor" });
    await flushMicrotasks(8);
    const tutorCabHtml = env5.elements.get("main").innerHTML;
    assert(tutorCabHtml.includes("Входящие заявки учеников") && !tutorCabHtml.includes("rt-status-pill"), "expected clean tutor requests view without rt-status-pill in header");
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(env5.elements.get("side-nav").innerHTML.includes(`>${pendingBeforeBid + 1}<`), "expected updated Заявки badge count in expanded tutor sidebar navigation");
    clickAction(env5, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    clickAction(env5, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    const calDefaultHtml = env5.elements.get("main").innerHTML;
    assert(!calDefaultHtml.includes("cal-sync-card") && calDefaultHtml.includes('data-a="tc-cal-import-modal"'), "expected clean default calendar without .cal-sync-card and with tc-cal-import-modal CTA");
    clickAction(env5, { a: "tc-cal-import-modal" });
    await flushMicrotasks(2);
    const calSyncOpenHtml = env5.elements.get("main").innerHTML;
    assert(
      calSyncOpenHtml.includes('data-f="tc-cal-import"') &&
      calSyncOpenHtml.includes('id="tc-ics-file"') &&
      calSyncOpenHtml.includes('id="tc-ics-url"') &&
      calSyncOpenHtml.includes('data-a="tc-cal-copy-ics"') &&
      calSyncOpenHtml.includes('class="tc-sync-apps"') &&
      !calSyncOpenHtml.includes("PRODID:-//Google Inc") &&
      !calSyncOpenHtml.includes('data-a="tc-cal-import-sample"'),
      "expected compact tc-cal-import popover with Google/Apple/.ics quick actions, URL/file import, hidden raw .ics textarea, and no sample demo button in production"
    );
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "1" });
      await flushMicrotasks(2);
    }
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "tc-cal-import" },
          elements: {
            icsText: {
              value: [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "BEGIN:VEVENT",
                "UID:sat-0700z",
                "DTSTART:20261121T070000Z",
                "DTEND:20261121T080000Z",
                "SUMMARY:Sat GCal 07:00 UTC",
                "END:VEVENT",
                "BEGIN:VEVENT",
                "UID:wed-0700z",
                "DTSTART:20261118T070000Z",
                "DTEND:20261118T080000Z",
                "SUMMARY:Wed GCal 07:00 UTC",
                "END:VEVENT",
                "END:VCALENDAR"
              ].join("\r\n")
            }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(3);
    const calSatConflict = env5.elements.get("main").innerHTML;
    assert(calSatConflict.includes("Конфликт GCal"), "expected imported .ics on Saturday 16:00 (booked lesson) to flag Конфликт GCal");
    clickAction(env5, { a: "tc-day", dow: "3" });
    await flushMicrotasks(2);
    const calAfterSample = env5.elements.get("main").innerHTML;
    assert(
      calAfterSample.includes("is-gcal-busy") && calAfterSample.includes("Занято в GCal") && calAfterSample.includes("16:00"),
      "expected imported .ics on Wednesday (dow: 3) to render 07:00 UTC event as 16:00 Занято в GCal slot in Yakutsk UTC+9"
    );
    if (isSunday) {
      clickAction(env5, { a: "tc-cal-week-step", delta: "-1" });
      await flushMicrotasks(2);
    }

    // Проверка воскресного (dow === 0) слота из .ics (07:00Z в Вс 22 нояб. 2026) без потери 0 || ""
    clickAction(env5, { a: "tc-day", dow: "0" });
    await flushMicrotasks(2);
    env5.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "tc-cal-import" },
          elements: {
            icsText: {
              value: [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "BEGIN:VEVENT",
                "UID:sun-dow-0",
                "DTSTART:20261122T070000Z",
                "DTEND:20261122T080000Z",
                "SUMMARY:Sunday GCal 07:00 UTC",
                "END:VEVENT",
                "END:VCALENDAR"
              ].join("\r\n")
            }
          }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(3);
    const calAfterSunday = env5.elements.get("main").innerHTML;
    assert(
      calAfterSunday.includes("is-gcal-busy") && calAfterSunday.includes("Sunday GCal 07:00 UTC") && calAfterSunday.includes("16:00"),
      "expected Sunday (dow: 0) GCal busy slot to render properly without falsy 0 || \"\" bug"
    );

    clickAction(env5, { a: "role-set", role: "student" });
    await flushMicrotasks(3);

    // 9. Проверка EGE.api, изоляции ux-ui/* (Zero API / Zero Business Data) и отсутствия клиентской админки
    assert(
      globalThis.EGE && globalThis.EGE.api &&
      typeof globalThis.EGE.api.request === "function" &&
      typeof globalThis.EGE.api.configure === "function" &&
      typeof globalThis.EGE.api.getBaseUrl === "function" &&
      typeof globalThis.EGE.api.health === "function" &&
      typeof globalThis.EGE.api.storageHealth === "function" &&
      globalThis.EGE.api.auth && typeof globalThis.EGE.api.auth.login === "function" &&
      globalThis.EGE.api.docs && typeof globalThis.EGE.api.docs.list === "function" &&
      globalThis.EGE.api.calendar && typeof globalThis.EGE.api.calendar.state === "function" &&
      globalThis.EGE.api.realtime && typeof globalThis.EGE.api.realtime.recent === "function" &&
      globalThis.EGE.api.media && typeof globalThis.EGE.api.media.uploadAvatar === "function" &&
      globalThis.EGE.api.verifications &&
      typeof globalThis.EGE.api.verifications.list === "function" &&
      typeof globalThis.EGE.api.verifications.upload === "function" &&
      !globalThis.EGE.api.admin &&
      !(globalThis.EGE.views && globalThis.EGE.views.admin),
      "expected centralized window.EGE.api module without public admin client or EGE.views.admin"
    );

    const uiKitFiles = [
      "ux-ui/components/icons.js",
      "ux-ui/components/hh-components.js",
      "ux-ui/components/charts.js",
      "ux-ui/components/tables.js",
      "ux-ui/components/kit.js",
      "ux-ui/brandbook/subsites.js",
      "ux-ui/brandbook/brandbook.js"
    ];
    for (const uif of uiKitFiles) {
      const txt = readFileText(uif);
      assert(
        !/\bfetch\s*\(/.test(txt) &&
        !txt.includes("EventSource") &&
        !txt.includes("WebSocket") &&
        !txt.includes("EGE.api") &&
        !txt.includes("EGE.tutors"),
        `expected zero API/network/business-data dependencies inside ${uif}`
      );
    }

    // Попытка переключиться на удалённую роль admin безопасно оставляет в роли student
    clickAction(env5, { a: "role-set", role: "admin" });
    await flushMicrotasks(3);
    assert(
      env5.elements.get("main").innerHTML.includes("tc-tg-rail") &&
      !env5.elements.get("main").innerHTML.includes("comm-head-seg") &&
      !env5.elements.get("side-nav").innerHTML.includes("Учёба") &&
      !env5.elements.get("side-nav").innerHTML.includes('data-v="teacher-agent"') &&
      env5.elements.get("side-nav").innerHTML.includes("Ещё") &&
      env5.elements.get("side-subjects-wrap").hidden === true &&
      env5.elements.get("side-subjects").innerHTML === "" &&
      !env5.elements.get("side-foot").innerHTML.includes("side-admin-pill"),
      "expected role-set=admin to fall back safely to student view without side-admin-pill"
    );

    // Проверка отсутствия переключателя 3/7 колонок в таблицах ученика (/study и /market)
    clickAction(env5, { a: "go", v: "study" });
    await flushMicrotasks(3);
    assert(!env5.elements.get("main").innerHTML.includes("3 колонки") && !env5.elements.get("main").innerHTML.includes("7 колонок"), "expected student /study tables to hide 3/7 cols switch");

    // 10. Проверка разделения на 2 отдельных сайта (HOST_SITE: student / tutor)
    const mkAuthedFetch = () => async (url) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: async () => {
        if (url === "/api/me") return { user: { id: 1, username: "demo", displayName: "Демо", authProvider: "local" }, ai: { enabled: false }, inviteRequired: false, providers: { local: true, google: false } };
        if (url === "/api/docs") return { docs: {} };
        return { ok: true };
      }
    });

    const envSiteStu = installGlobals({ host: { backend: true, site: "student" }, fetch: mkAuthedFetch() });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    assert(
      envSiteStu.elements.get("main").innerHTML.includes("tc-tg-rail") && !envSiteStu.elements.get("main").innerHTML.includes("comm-head-seg") && envSiteStu.elements.get("main").innerHTML.includes('id="comm-chat-workspace"') &&
      !envSiteStu.elements.get("side-foot").innerHTML.includes("side-site-links") &&
      !envSiteStu.elements.get("side-foot").innerHTML.includes('href="/admin"') &&
      envSiteStu.elements.get("tutor-balance-dock").hidden === true,
      "expected site=student to render Главная without .side-site-links or /admin, and hidden #tutor-balance-dock"
    );

    const envSiteTut = installGlobals({ host: { backend: true, site: "tutor" }, fetch: mkAuthedFetch() });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    assert(
      envSiteTut.elements.get("main").innerHTML.includes("Входящие заявки учеников") &&
      !envSiteTut.elements.get("side-foot").innerHTML.includes("side-site-links") &&
      !envSiteTut.elements.get("side-foot").innerHTML.includes('href="/admin"') &&
      envSiteTut.elements.get("side-foot").innerHTML.includes("side-tutor-bal") &&
      envSiteTut.elements.get("tutor-balance-dock").hidden === true,
      "expected site=tutor to render cabinet without .side-site-links or /admin, #side-balance-slot tutor balance, and hidden #tutor-balance-dock"
    );
    const indexHtml = readFileText("frontend/index.html");
    assert(
      indexHtml.includes('id="side-resizer"') &&
      !indexHtml.includes('id="side-collapse-btn"') &&
      indexHtml.includes('id="side-expand-btn"'),
      "expected index.html to include draggable #side-resizer and #side-expand-btn without #side-collapse-btn"
    );
    clickAction(envSiteTut, { a: "side-collapse-toggle" });
    assert(globalThis.document.body.classList.contains("is-side-collapsed") === true, "expected side-collapse-toggle to collapse left sidebar");
    clickAction(envSiteTut, { a: "side-collapse-toggle" });
    assert(globalThis.document.body.classList.contains("is-side-collapsed") === false, "expected second side-collapse-toggle to expand left sidebar");
    const balCompactHtml = globalThis.EGE.kit.sideTutorBalanceHTML({ availableRub: 44004, escrowRub: 12888, action: "tc-payout-open" });
    assert(
      balCompactHtml.includes("side-tutor-escrow") &&
      balCompactHtml.includes("Доступно 44") &&
      balCompactHtml.includes("Вывести"),
      "expected sideTutorBalanceHTML to include .side-tutor-escrow and full tooltip on withdraw button"
    );
    const resizerTarget = { id: "side-resizer" };
    for (let i = 0; i < 4; i += 1) {
      envSiteTut.emitDoc("keydown", { key: "ArrowLeft", target: resizerTarget, preventDefault() {} });
    }
    assert(
      globalThis.document.body.classList.contains("is-side-compact") === true,
      "expected narrowing sidebar below 242px via #side-resizer to toggle body.is-side-compact"
    );
    envSiteTut.emitDoc("keydown", { key: "Home", target: resizerTarget, preventDefault() {} });
    assert(
      globalThis.document.body.classList.contains("is-side-compact") === false,
      "expected Home on #side-resizer to restore default width and clear is-side-compact"
    );
    const prevActiveForKb = globalThis.document.activeElement;
    envSiteTut.emitDoc("focusin", { target: { tagName: "INPUT", type: "checkbox", disabled: false, readOnly: false } });
    assert(
      globalThis.document.body.classList.contains("is-kb-open") === false,
      "expected focusing a checkbox not to toggle body.is-kb-open"
    );
    const mockTaEl = { tagName: "TEXTAREA", disabled: false, readOnly: false };
    globalThis.document.activeElement = mockTaEl;
    envSiteTut.emitDoc("focusin", { target: mockTaEl });
    assert(
      globalThis.document.body.classList.contains("is-kb-open") === true,
      "expected focusing a textarea to toggle body.is-kb-open"
    );
    globalThis.document.activeElement = prevActiveForKb;
    envSiteTut.emitDoc("focusout", { target: mockTaEl });
    if (typeof setTimeout !== "function") {
      assert(
        globalThis.document.body.classList.contains("is-kb-open") === false,
        "expected focusout from textarea without active text input to clear body.is-kb-open"
      );
    } else {
      clickAction(envSiteTut, { a: "go", v: "profile" });
      await flushMicrotasks(2);
      assert(
        globalThis.document.body.classList.contains("is-kb-open") === false,
        "expected navigating views after blur to cancel pending timer and clear body.is-kb-open"
      );
    }

    // 11. Проверка баннера cookies, модалки настроек, 152-ФЗ в профиле и согласия при оплате
    const envLegal = installGlobals({ host: { backend: true, site: "student" }, fetch: mkAuthedFetch() });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    const cookieBannerEl = envLegal.elements.get("cookie-banner");
    assert(
      cookieBannerEl.hidden === false &&
      cookieBannerEl.innerHTML.includes('data-a="cookie-accept-all"') &&
      cookieBannerEl.innerHTML.includes('Принять всё') &&
      cookieBannerEl.innerHTML.includes('data-a="cookie-settings"') &&
      cookieBannerEl.innerHTML.includes('Подробнее') &&
      !cookieBannerEl.innerHTML.includes('data-a="cookie-accept-necessary"'),
      "expected initial render without stored consent to display #cookie-banner with strictly 2 actions (Принять всё, Подробнее)"
    );
    clickAction(envLegal, { a: "cookie-settings" });
    await flushMicrotasks(2);
    const cookieModalHtml = envLegal.elements.get("modal-root").innerHTML;
    assert(
      cookieBannerEl.hidden === true &&
      cookieModalHtml.includes('id="cookie-modal-title"') &&
      cookieModalHtml.includes('class="sheet-foot cookie-modal-foot"') &&
      cookieModalHtml.includes('role="switch"') &&
      cookieModalHtml.includes('cookie-switch-track') &&
      cookieModalHtml.includes('Включено') &&
      cookieModalHtml.includes('Выключено') &&
      cookieModalHtml.includes('data-a="cookie-toggle-analytics"') &&
      cookieModalHtml.includes('data-a="cookie-accept-necessary"') &&
      cookieModalHtml.includes('data-a="cookie-save-custom"') &&
      !cookieModalHtml.includes('data-a="cookie-accept-all"'),
      "expected cookie-settings to open cookie preferences sheet with sliding switches and strictly 2 footer buttons"
    );
    clickAction(envLegal, { a: "cookie-toggle-analytics" });
    await flushMicrotasks(1);
    clickAction(envLegal, { a: "cookie-save-custom" });
    await flushMicrotasks(3);
    assert(
      !envLegal.elements.get("modal-root").innerHTML.includes('id="cookie-modal-title"') &&
      cookieBannerEl.hidden === true &&
      String(envLegal.lsMap["vektor-ege:cookie-consent:v1"] || "").includes('"analytics":false') &&
      globalThis.document.documentElement.dataset.cookieAnalytics === "0",
      "expected cookie-save-custom to close modal, persist consent to localStorage, keep banner hidden, and set dataset.cookieAnalytics=0"
    );

    clickAction(envLegal, { a: "go", v: "profile" });
    await flushMicrotasks(3);
    const profLegalHtml = envLegal.elements.get("main").innerHTML;
    assert(
      profLegalHtml.includes('id="stu-legal-card"') &&
      profLegalHtml.includes("Cookies: только необходимые") &&
      profLegalHtml.includes('href="/terms"') &&
      profLegalHtml.includes('href="/refunds"') &&
      profLegalHtml.includes('href="/privacy"'),
      "expected student profile to render #stu-legal-card with current cookie state and legal links"
    );
    clickAction(envLegal, { a: "cookie-accept-all" });
    await flushMicrotasks(3);
    assert(
      globalThis.document.documentElement.dataset.cookieAnalytics === "1" &&
      envLegal.elements.get("main").innerHTML.includes("Cookies: необходимые + аналитика включена"),
      "expected cookie-accept-all to enable analytics dataset flag and update profile status"
    );
    clickAction(envLegal, { a: "bal-open" });
    await flushMicrotasks(2);
    const balLegalHtml = envLegal.elements.get("modal-root").innerHTML;
    assert(
      balLegalHtml.includes("bal-legal-note") &&
      balLegalHtml.includes('href="/terms"') &&
      balLegalHtml.includes('href="/refunds"') &&
      balLegalHtml.includes('href="/privacy"'),
      "expected balance topup modal to display .bal-legal-note linking /terms, /refunds, and /privacy"
    );

    // 12. Тишина колокольчика при обычных кликах, анимация нажатия и уведомление по клику в WhatsApp
    clickAction(envLegal, { a: "bal-close" });
    await flushMicrotasks(1);
    const routineClasses = new Set(["btn", "soft"]);
    const makeRoutineTarget = (a, extra) => ({
      tagName: "BUTTON",
      dataset: Object.assign({ a }, extra || {}),
      classList: {
        add(c) { routineClasses.add(c); },
        remove(c) { routineClasses.delete(c); },
        contains(c) { return routineClasses.has(c); }
      },
      closest(sel) {
        if (!sel) return null;
        if (sel.includes("[data-a]") || sel.includes("button") || sel.includes(".btn")) return this;
        return null;
      }
    });
    const themeBtn = makeRoutineTarget("theme-toggle");
    envLegal.emitDoc("click", { target: themeBtn, preventDefault() {} });
    await flushMicrotasks(2);
    assert(routineClasses.has("is-tap-pulse"), "expected clicking button to apply .is-tap-pulse tactile feedback class");
    clickAction(envLegal, { a: "go", v: "market" });
    clickAction(envLegal, { a: "mkt-quick-eng" });
    clickAction(envLegal, { a: "mkt-reset" });
    await flushMicrotasks(3);
    assert(
      envLegal.elements.get("top-notifs-cnt").hidden === true &&
      envLegal.elements.get("side-notifs-cnt").hidden === true,
      "expected routine theme/navigation/filter button clicks NOT to spam notification bell"
    );

    const waClasses = new Set(["btn-msg", "is-wa", "is-hold-add"]);
    const waTarget = {
      tagName: "A",
      href: "https://wa.me/79142100500",
      dataset: { holdCh: "wa", tutorName: "Анна Соколова" },
      getAttribute(k) { return k === "href" ? this.href : null; },
      classList: {
        add(c) { waClasses.add(c); },
        remove(c) { waClasses.delete(c); },
        contains(c) { return waClasses.has(c); }
      },
      closest(sel) {
        if (!sel) return null;
        if (sel.includes("a.btn-msg") || sel.includes(".btn-msg") || sel.includes("button")) return this;
        return null;
      }
    };
    envLegal.emitDoc("click", { target: waTarget, preventDefault() {} });
    await flushMicrotasks(2);
    assert(
      envLegal.elements.get("toast").innerHTML.includes("Написали в WhatsApp") &&
      envLegal.elements.get("toast").innerHTML.includes("Анна Соколова") &&
      envLegal.elements.get("top-notifs-cnt").hidden === false &&
      envLegal.elements.get("top-notifs-cnt").textContent === "1",
      "expected clicking active WhatsApp button to show Написали в WhatsApp notification and increment bell count to 1"
    );
    clickAction(envLegal, { a: "notif-open" });
    await flushMicrotasks(1);
    assert(
      envLegal.elements.get("modal-root").innerHTML.includes("Написали в WhatsApp") &&
      envLegal.elements.get("modal-root").innerHTML.includes("Анна Соколова"),
      "expected WhatsApp outreach notification inside notification bell inbox"
    );

    // 13. Продакшн-режим (demoMode: false) и удаление / выгрузка ПДн (152-ФЗ)
    let prodDeleteCalled = false;
    let prodExportCalled = false;
    const prodFetch = async (url, opts) => {
      const method = (opts && opts.method) || "GET";
      if (url === "/api/me" && method === "GET") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({
            user: { id: 42, username: "prod_stu", displayName: "Продакшн Ученик", authProvider: "local" },
            ai: { enabled: false },
            inviteRequired: false,
            demoMode: false,
            providers: { local: true, phone: true, google: false }
          })
        };
      }
      if (url === "/api/me/export") {
        prodExportCalled = true;
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({ schema: "vektor-ege-personal-data-v1", legalBasis: "152-FZ", account: { id: 42, username: "prod_stu" } })
        };
      }
      if (url === "/api/me" && method === "DELETE") {
        prodDeleteCalled = true;
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({ ok: true, deleted: true, userId: 42 })
        };
      }
      if (url === "/api/docs") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({ docs: {} })
        };
      }
      if (url === "/api/market/state") {
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({
            ok: true,
            authenticated: true,
            wallet: { balanceRub: 5000, initialPaid: true, planId: "trial5k" },
            bookings: [{
              id: "bk-prod-1",
              tutorId: "tut-sokolova",
              tutorName: "Анна Соколова",
              subject: "eng",
              subjectName: "Английский язык",
              exam: "ЕГЭ",
              format: "Онлайн",
              city: "Якутск",
              dayIso: "2026-11-26",
              dayLabel: "Чт, 26 нояб.",
              hour: "16:00",
              offerPrice: 1200,
              tutorPrice: 1200,
              status: "pending"
            }]
          })
        };
      }
      return {
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: async () => ({ ok: true })
      };
    };
    const envProd = installGlobals({ host: { backend: true, site: "student", demoMode: false }, fetch: prodFetch });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envProd, { a: "comm-tab", tab: "bids" });
    await flushMicrotasks(4);
    const prodHomeHtml = envProd.elements.get("main").innerHTML;
    assert(
      prodHomeHtml.includes("bk-prod-1") &&
      prodHomeHtml.includes("Ожидаем ответ преподавателя") &&
      !prodHomeHtml.includes('data-a="mkt-sim-accept"'),
      "expected production demoMode=false to hide mkt-sim-accept button on pending student bookings"
    );
    clickAction(envProd, { a: "mkt-sim-accept", id: "bk-prod-1" });
    await flushMicrotasks(3);
    assert(
      envProd.elements.get("main").innerHTML.includes("Ожидаем ответ преподавателя") &&
      envProd.elements.get("toast").textContent.includes("преподаватель"),
      "expected production mkt-sim-accept handler to reject student self-confirm"
    );

    clickAction(envProd, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    const prodProfHtml = envProd.elements.get("main").innerHTML;
    assert(
      prodProfHtml.includes('data-a="account-export"') &&
      prodProfHtml.includes('data-a="account-delete-ask"'),
      "expected #stu-legal-card to render 152-FZ personal data export and account delete buttons"
    );
    clickAction(envProd, { a: "account-export" });
    await flushMicrotasks(4);
    assert(
      prodExportCalled &&
      envProd.elements.get("main").innerHTML.includes("vektor-ege-personal-data-v1"),
      "expected account-export to call GET /api/me/export and populate JSON bundle"
    );
    clickAction(envProd, { a: "account-delete-ask" });
    await flushMicrotasks(2);
    assert(
      envProd.elements.get("main").innerHTML.includes('id="stu-delete-account-confirm"') &&
      envProd.elements.get("main").innerHTML.includes('data-a="account-delete-do"'),
      "expected account-delete-ask to show inline #stu-delete-account-confirm confirmation"
    );
    clickAction(envProd, { a: "account-delete-do" });
    await flushMicrotasks(6);
    assert(
      prodDeleteCalled &&
      !envProd.lsMap["vektor-ege:v1"] &&
      !envProd.lsMap["vektor-ege:market"] &&
      envProd.elements.get("toast").textContent.includes("удалены"),
      "expected account-delete-do to call DELETE /api/me, clear localStorage, and notify user"
    );

    // Production OTP modal must never render hardcoded 4829 demo push
    const envProdOtp = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url) => ({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: async () => {
          if (url === "/api/me") return { user: null, demoMode: false, providers: { local: true, phone: true } };
          if (url === "/api/auth/phone/send") return { ok: true, phone: "+7 (914) 210-05-11", digits: "79142100511", channel: "wa", channelName: "WhatsApp", demoMode: false };
          return { ok: true };
        }
      })
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    clickAction(envProdOtp, { a: "auth-open" });
    await flushMicrotasks(2);
    envProdOtp.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: { phone: { value: "+7 (914) 210-05-11" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(6);
    const prodOtpModalHtml = envProdOtp.elements.get("modal-root").innerHTML;
    assert(
      prodOtpModalHtml.includes('id="cv-d0"') &&
      !prodOtpModalHtml.includes("cv-demo-push") &&
      !prodOtpModalHtml.includes('data-a="cv-autofill"') &&
      !prodOtpModalHtml.includes("4829"),
      "expected production OTP verify modal to omit cv-demo-push, cv-autofill, and hardcoded 4829"
    );

    // 14. Профильная привязка Telegram-бота (deep link и тумблер уведомлений)
    let tgLinked = false;
    let tgNotifs = true;
    const envTgBot = installGlobals({
      host: { backend: true, site: "student" },
      fetch: async (url, opts) => {
        const method = (opts && opts.method) || "GET";
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: { id: 77, username: "tg_bot_stu", displayName: "Тимур Б.", authProvider: "local" },
              telegramBotUsername: "vektor_ege_bot",
              ai: { enabled: false },
              providers: { local: true, phone: true, telegram: true }
            })
          };
        }
        if (url === "/api/docs") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ docs: { profile: { workspaceMode: "student" } } }) };
        }
        if (url === "/api/telegram/link-token" && method === "POST") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, token: "demo123", botUsername: "vektor_ege_bot", deepLink: "https://t.me/vektor_ege_bot?start=link_demo123", expiresInSec: 900 })
          };
        }
        if (url === "/api/telegram/status") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              linked: tgLinked,
              botUsername: "vektor_ege_bot",
              binding: tgLinked ? { chatId: "7707", telegramUsername: "timur_tg", notificationsEnabled: tgNotifs } : null
            })
          };
        }
        if (url === "/api/telegram/notifications" && method === "PATCH") {
          tgNotifs = !tgNotifs;
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, binding: { chatId: "7707", telegramUsername: "timur_tg", notificationsEnabled: tgNotifs } })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envTgBot, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    assert(
      envTgBot.elements.get("main").innerHTML.includes('data-a="pf-link-tg-bot"'),
      "expected student profile to show Подключить бота button when telegramBotUsername is configured"
    );
    clickAction(envTgBot, { a: "pf-link-tg-bot" });
    await flushMicrotasks(4);
    assert(
      envTgBot.elements.get("main").innerHTML.includes('id="pf-tg-bot-link-box"') &&
      envTgBot.elements.get("main").innerHTML.includes("https://t.me/vektor_ege_bot?start=link_demo123"),
      "expected clicking pf-link-tg-bot to display Telegram deep link card"
    );
    tgLinked = true;
    clickAction(envTgBot, { a: "pf-tg-check" });
    await flushMicrotasks(4);
    assert(
      envTgBot.elements.get("main").innerHTML.includes("Бот активен ✓") &&
      envTgBot.elements.get("main").innerHTML.includes('data-a="pf-tg-notify-toggle"'),
      "expected pf-tg-check after /start to show Бот активен and notification toggle button"
    );

    // 15. Кнопки «Для ученика» / «Для преподавателя» и ?auth=register открывают соответствующую регистрацию
    const anonFetch = async (url) => ({
      ok: true,
      status: 200,
      headers: { get: () => "application/json" },
      json: async () => {
        if (url === "/api/me") return { user: null, providers: { local: true, phone: true, google: true, telegram: true } };
        if (url === "/api/market/directions") return { ok: true, directions: [] };
        return { ok: true };
      }
    });
    const envRegLinks = installGlobals({ host: { backend: true }, fetch: anonFetch });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);

    clickAction(envRegLinks, { a: "auth-register-open", role: "student" });
    await flushMicrotasks(3);
    const stuRegModal = envRegLinks.elements.get("modal-root").innerHTML;
    assert(
      stuRegModal.includes("Вход в аккаунт") &&
      !stuRegModal.includes('data-a="auth-tab"') &&
      !stuRegModal.includes('data-a="auth-role"') &&
      !stuRegModal.includes('data-a="auth-guest"') &&
      stuRegModal.includes('class="icon-btn sm auth-close-btn"') &&
      stuRegModal.includes('data-a="auth-modal-close"'),
      "expected auth-register-open[role=student] to open unified auth modal with desktop close button"
    );

    clickAction(envRegLinks, { a: "auth-modal-close" });
    await flushMicrotasks(2);
    assert(envRegLinks.elements.get("modal-root").innerHTML === "", "expected desktop auth-close-btn click to close auth modal");

    const baseModalCss = readFileText("ux-ui/styles/base.css");
    const mktModalCss = readFileText("frontend/styles/marketplace.css");
    assert(
      baseModalCss.includes("background: var(--surface); color: var(--ink);") &&
      mktModalCss.includes(".sheet-body.auth-modal-shell .h2 { color: var(--ink); }") &&
      mktModalCss.includes(".auth-close-btn {"),
      "expected .modal-card and auth modal heading to explicitly lock ink contrast and desktop .auth-close-btn styles"
    );

    clickAction(envRegLinks, { a: "auth-register-open", role: "tutor" });
    await flushMicrotasks(3);
    const tutRegModal = envRegLinks.elements.get("modal-root").innerHTML;
    assert(
      tutRegModal.includes("Вход в аккаунт") &&
      !tutRegModal.includes('data-a="auth-tab"') &&
      !tutRegModal.includes('data-a="auth-role"') &&
      tutRegModal.includes("role=tutor"),
      "expected auth-register-open[role=tutor] to open unified auth modal with tutor OAuth role"
    );

    clickAction(envRegLinks, { a: "auth-modal-open" });
    await flushMicrotasks(3);
    const resetLoginModal = envRegLinks.elements.get("modal-root").innerHTML;
    assert(
      resetLoginModal.includes("Вход в аккаунт") &&
      !resetLoginModal.includes('data-a="auth-tab"'),
      "expected auth-modal-open to keep unified Вход в аккаунт modal without mode tabs"
    );

    const envTutQueryReg = installGlobals({ host: { backend: true, site: "tutor" }, search: "?auth=register", fetch: anonFetch });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    const queryTutModal = envTutQueryReg.elements.get("modal-root").innerHTML;
    assert(
      queryTutModal.includes("Вход в аккаунт") &&
      !queryTutModal.includes('data-a="auth-tab"') &&
      !queryTutModal.includes('data-a="auth-role"') &&
      queryTutModal.includes("role=tutor"),
      "expected /tutor?auth=register to auto-open unified tutor auth modal cleanly"
    );

    // 14. Яндекс Метрика запускается строго после согласия в cookie-баннере и выключается при отзыве
    const envYm = installGlobals({ host: { backend: true, ymId: "98765432", ymWebvisor: false }, fetch: anonFetch });
    const injectedScripts = [];
    globalThis.document.head = {
      appendChild(node) { injectedScripts.push(node); }
    };
    globalThis.document.createElement = (tag) => ({ tagName: String(tag || "").toUpperCase(), dataset: {}, async: false, src: "" });
    globalThis.document.cookie = "";
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(8);
    assert(EGE.analytics && EGE.analytics.getCounterId() === "98765432", "expected numeric ymId in EGE.analytics");
    assert(EGE.analytics.getState().active === false && injectedScripts.length === 0, "expected Yandex Metrika inactive before consent");

    clickAction(envYm, { a: "cookie-accept-necessary" });
    await flushMicrotasks(2);
    assert(EGE.analytics.getState().active === false && injectedScripts.length === 0, "expected Yandex Metrika inactive on necessary-only cookies");

    clickAction(envYm, { a: "cookie-accept-all" });
    await flushMicrotasks(2);
    assert(
      EGE.analytics.getState().active === true &&
      EGE.analytics.getState().initialized === true &&
      injectedScripts.length === 1 &&
      injectedScripts[0].src === "https://mc.yandex.ru/metrika/tag.js" &&
      typeof globalThis.ym === "function",
      "expected Yandex Metrika tag.js and ym() init after analytics cookie consent"
    );

    clickAction(envYm, { a: "go", v: "fees" });
    await flushMicrotasks(3);
    assert(EGE.analytics.getState().hitsCount >= 1 && EGE.analytics.getState().lastHitPath === "/#fees", "expected SPA navigation hit in Yandex Metrika");

    clickAction(envYm, { a: "cookie-settings" });
    await flushMicrotasks(2);
    clickAction(envYm, { a: "cookie-toggle-analytics" });
    await flushMicrotasks(2);
    clickAction(envYm, { a: "cookie-save-custom" });
    await flushMicrotasks(2);
    assert(EGE.analytics.getState().active === false && globalThis.disableYaCounter98765432 === true, "expected disabling analytics consent to turn off Yandex Metrika");

    // 18. Google OAuth ?role=&next= и настоящий Telegram Login Widget вместо перехода на ввод телефона
    const mountedTgScripts = [];
    const tgLoginPosts = [];
    let currentTgSessionUser = null;
    const envTgAuth = installGlobals({
      host: { backend: true },
      fetch: async (url, opts) => {
        const method = (opts && opts.method) || "GET";
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: currentTgSessionUser,
              providers: { local: true, phone: true, google: true, telegram: true },
              telegramBotUsername: "vektor_ege_bot",
              telegramBotId: "123456"
            })
          };
        }
        if (url === "/api/auth/telegram/login" && method === "POST") {
          const parsed = JSON.parse((opts && opts.body) || "{}");
          tgLoginPosts.push(parsed);
          currentTgSessionUser = {
            id: 909,
            username: "tg_tut",
            displayName: "Тимур Учитель",
            role: parsed.role === "tutor" ? "tutor" : "student",
            authProvider: "telegram"
          };
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              user: currentTgSessionUser,
              binding: { chatId: "777", telegramUsername: "timur_t", notificationsEnabled: true }
            })
          };
        }
        if (url === "/api/docs") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ docs: { profile: { workspaceMode: "tutor" } } }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    const fakeTgSlot = {
      id: "auth-tg-widget-slot",
      dataset: {},
      children: [],
      appendChild(node) { this.children.push(node); mountedTgScripts.push(node); }
    };
    const fakeTgWrap = {
      id: "auth-tg-widget-wrap",
      classList: { add() {}, remove() {}, contains() { return false; } }
    };
    const origGetById = globalThis.document.getElementById;
    globalThis.document.getElementById = (id) => {
      if (id === "auth-tg-widget-slot") {
        const mHtml = envTgAuth.elements.get("modal-root").innerHTML;
        return mHtml.includes('id="auth-tg-widget-slot"') ? fakeTgSlot : null;
      }
      if (id === "auth-tg-widget-wrap") return fakeTgWrap;
      return origGetById(id);
    };
    globalThis.document.createElement = (tag) => ({
      tagName: String(tag || "").toUpperCase(),
      dataset: {},
      attrs: {},
      setAttribute(k, v) { this.attrs[k] = v; },
      async: false,
      src: ""
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);

    clickAction(envTgAuth, { a: "auth-modal-open" });
    await flushMicrotasks(3);
    const stuAuthModal = envTgAuth.elements.get("modal-root").innerHTML;
    assert(
      stuAuthModal.includes('href="/api/auth/google/start?role=student&amp;next=%2F"'),
      "expected student auth modal Google button to include role=student and next=/"
    );
    fakeTgSlot.dataset = {};
    clickAction(envTgAuth, { a: "auth-role", role: "tutor" });
    await flushMicrotasks(3);
    const tutAuthModal = envTgAuth.elements.get("modal-root").innerHTML;
    assert(
      tutAuthModal.includes('href="/api/auth/google/start?role=tutor&amp;next=%2Ftutor"') &&
      mountedTgScripts.some((s) =>
        s.src === "https://telegram.org/js/telegram-widget.js?22" &&
        s.attrs["data-telegram-login"] === "vektor_ege_bot" &&
        s.attrs["data-onauth"] === "onTelegramAuth(user)"
      ),
      "expected tutor auth modal to pass role=tutor&next=/tutor to Google OAuth and mount Telegram Login Widget script"
    );

    assert(typeof globalThis.onTelegramAuth === "function", "expected global onTelegramAuth callback");
    await globalThis.onTelegramAuth({
      id: 777,
      first_name: "Тимур",
      auth_date: 1795420000,
      hash: "0123456789abcdef0123456789abcdef"
    });
    await flushMicrotasks(12);
    assert(
      tgLoginPosts.length === 1 &&
      tgLoginPosts[0].role === "tutor" &&
      envTgAuth.elements.get("modal-root").innerHTML === "" &&
      envTgAuth.elements.get("main").innerHTML.includes("Входящие заявки учеников"),
      "expected onTelegramAuth callback to POST role=tutor to /api/auth/telegram/login and enter tutor cabinet"
    );

    // 17b. Первый вход нового аккаунта: 3-карточный онбординг режима + переключатель 3 режимов в Настройках и обновлённые меню
    {
      const savedDocs = [];
      const envWsModes = installGlobals({
        host: { backend: true },
        fetch: async (url, opts) => {
          const j = (body) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
          if (url === "/api/me") {
            return j({
              user: { id: 912, username: "multi_u", displayName: "Алексей", role: "student", authProvider: "telegram" },
              providers: { local: true, phone: true, google: true, telegram: true }
            });
          }
          if (url === "/api/docs" && opts && opts.method === "PUT") {
            try { savedDocs.push(JSON.parse(opts.body || "{}")); } catch (e) {}
            return j({ ok: true });
          }
          if (url === "/api/docs") return j({ docs: {} });
          if (url === "/api/telegram/status") return j({ ok: true, linked: false, binding: null });
          if (url === "/api/tutors?limit=200") return j({ ok: true, tutors: [] });
          if (url === "/api/tutor/summary") return j({ ok: true, summary: { bookingCount: 0, bookings: [] } });
          return j({ ok: true, directions: [], bids: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);

      const onbHtml = envWsModes.elements.get("modal-root").innerHTML;
      assert(
        onbHtml.includes("Выберите рабочий режим") &&
        onbHtml.includes('data-a="ws-mode-pick" data-mode="tutor"') &&
        onbHtml.includes('data-a="ws-mode-pick" data-mode="student"') &&
        onbHtml.includes('data-a="ws-mode-pick" data-mode="ai"') &&
        onbHtml.includes("Преподаватель") &&
        onbHtml.includes("Ученик") &&
        onbHtml.includes("ИИ-пользователь"),
        "expected 3-option workspace onboarding modal on first login without workspaceMode"
      );

      clickAction(envWsModes, { a: "ws-mode-pick", mode: "tutor" });
      await flushMicrotasks(8);
      assert(envWsModes.elements.get("modal-root").innerHTML === "", "expected ws-mode-pick to close onboarding modal");
      const tutSideAfterPick = envWsModes.elements.get("side-nav").innerHTML;
      assert(!tutSideAfterPick.includes('data-v="teacher-agent"'), "expected ИИ omitted from tutor unified #side-nav");
      for (const lbl of ["Календарь", "Общение", "Ещё"]) {
        assert(tutSideAfterPick.includes(lbl), `expected tutor unified sidebar primary item after pick: ${lbl}`);
      }
      assert(envWsModes.elements.get("side-ta-slot").innerHTML.includes("Новый чат"), "expected #side-ta-slot with Новый чат for tutor");
      clickAction(envWsModes, { a: "side-nav-more-toggle" });
      await flushMicrotasks(1);
      const tutSideExpanded = envWsModes.elements.get("side-nav").innerHTML;
      for (const lbl of ["Заявки", "Календарь", "Ученики", "Общение", "Поиск", "Курсы", "Проверка"]) {
        assert(tutSideExpanded.includes(lbl), `expected tutor expanded sidebar item after pick: ${lbl}`);
      }
      clickAction(envWsModes, { a: "side-nav-more-toggle" });
      await flushMicrotasks(1);

      clickAction(envWsModes, { a: "go", v: "tutor-profile" });
      await flushMicrotasks(6);
      const tutProfHtml = envWsModes.elements.get("main").innerHTML;
      assert(
        tutProfHtml.includes('id="ws-mode-settings-card"') &&
        tutProfHtml.includes('data-a="ws-mode-set" data-mode="tutor" aria-pressed="true"') &&
        tutProfHtml.includes('data-a="ws-mode-set" data-mode="student"') &&
        tutProfHtml.includes('data-a="ws-mode-set" data-mode="ai"'),
        "expected tutor profile settings to embed 3-option workspace switcher with tutor active"
      );

      clickAction(envWsModes, { a: "ws-mode-set", mode: "ai" });
      await flushMicrotasks(8);
      const aiSide = envWsModes.elements.get("side-nav").innerHTML;
      const aiProfHtml = envWsModes.elements.get("main").innerHTML;
      assert(!aiSide.includes("Учёба"), "expected Учёба removed from AI user sidebar");
      assert(!aiSide.includes("Поиск") && !aiSide.includes("Курсы") && !aiSide.includes("Ещё") && !aiSide.includes('data-v="teacher-agent"'), "expected Поиск, Курсы, Ещё, and ИИ link hidden from AI user unified sidebar");
      for (const lbl of ["Календарь", "Общение"]) {
        assert(aiSide.includes(lbl), `expected AI user sidebar item: ${lbl}`);
      }
      assert(envWsModes.elements.get("side-ta-slot").innerHTML.includes("Новый чат"), "expected #side-ta-slot with Новый чат for AI user");
      assert(
        aiProfHtml.includes('data-a="ws-mode-set" data-mode="ai" aria-pressed="true"') &&
        envWsModes.lsMap["vektor-ege:workspace-mode"] === "ai",
        "expected ws-mode-set ai to switch to AI user mode inside profile settings"
      );

      clickAction(envWsModes, { a: "ws-mode-set", mode: "student" });
      await flushMicrotasks(8);
      const stuSide = envWsModes.elements.get("side-nav").innerHTML;
      const stuProfHtml = envWsModes.elements.get("main").innerHTML;
      assert(!stuSide.includes("Учёба") && !stuSide.includes('data-v="teacher-agent"'), "expected Учёба and ИИ link omitted from student unified sidebar");
      for (const lbl of ["Календарь", "Общение", "Ещё"]) {
        assert(stuSide.includes(lbl), `expected student unified sidebar item: ${lbl}`);
      }
      clickAction(envWsModes, { a: "side-nav-more-toggle" });
      await flushMicrotasks(1);
      const stuSideExpanded = envWsModes.elements.get("side-nav").innerHTML;
      for (const lbl of ["Календарь", "Общение", "Поиск", "Курсы"]) {
        assert(stuSideExpanded.includes(lbl), `expected student expanded sidebar item: ${lbl}`);
      }
      clickAction(envWsModes, { a: "side-nav-more-toggle" });
      await flushMicrotasks(1);
      assert(
        stuProfHtml.includes('data-a="ws-mode-set" data-mode="student" aria-pressed="true"') &&
        envWsModes.lsMap["vektor-ege:workspace-mode"] === "student",
        "expected ws-mode-set student to keep unified nav items and persist student mode"
      );
    }

    // 17c. Обязательный ввод номера телефона после входа через Telegram Login Widget без OTP/Telegram-бота (кнопка «Сохранить»)
    {
      let tgUserMand = null;
      const phoneSaveCalls = [];
      const phoneSendCalls = [];
      const envPhoneMand = installGlobals({
        host: { backend: true },
        fetch: async (url, init = {}) => {
          const j = (d, s = 200) => ({ ok: s < 400, status: s, headers: { get: () => "application/json" }, json: async () => d });
          const body = init && init.body ? JSON.parse(init.body) : {};
          if (url === "/api/me") {
            return j({
              user: tgUserMand,
              phoneRequired: true,
              providers: { local: false, phone: true, google: false, telegram: true },
              telegramBotUsername: "vektor_ege_bot"
            });
          }
          if (url === "/api/auth/telegram/login") {
            tgUserMand = {
              id: 991,
              username: "tg_991",
              displayName: "ТГ без телефона",
              role: "student",
              authProvider: "telegram",
              phone: "",
              phoneVerified: false,
              contactVerified: false,
              workspaceMode: "student",
              createdAt: 1700000000
            };
            return j({ ok: true, user: tgUserMand, binding: null });
          }
          if (url === "/api/auth/phone/send") {
            phoneSendCalls.push(body);
            return j({ ok: true });
          }
          if (url === "/api/auth/phone/save") {
            phoneSaveCalls.push(body);
            tgUserMand = {
              ...tgUserMand,
              phone: body.phone || "+7 (914) 222-33-44",
              phoneVerified: true,
              contactVerified: true
            };
            return j({ ok: true, user: tgUserMand, phone: tgUserMand.phone, linked: true });
          }
          if (url === "/api/docs") return j({ docs: { profile: { workspaceMode: "student" } } });
          if (url === "/api/telegram/status") return j({ ok: true, linked: false, binding: null });
          if (url === "/api/tutors?limit=200") return j({ ok: true, tutors: [] });
          return j({ ok: true, directions: [], bids: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(10);

      globalThis.onTelegramAuth({ id: 991, first_name: "ТГ", auth_date: Math.floor(Date.now() / 1000), hash: "abc" });
      await flushMicrotasks(12);

      const cvHtml0 = envPhoneMand.elements.get("modal-root").innerHTML;
      assert(
        cvHtml0.includes('data-f="contact-verify-send"') &&
        cvHtml0.includes("Укажите номер телефона") &&
        cvHtml0.includes(">Сохранить</button>") &&
        !cvHtml0.includes('data-a="cv-tg-bot-start"') &&
        cvHtml0.includes('data-a="auth-logout"'),
        "expected Telegram Login Widget user with phoneVerified:false to open mandatory phone input modal with Сохранить button and logout option"
      );

      // Модалку обязательного ввода телефона нельзя закрыть кнопкой или Escape
      clickAction(envPhoneMand, { a: "cv-close" });
      await flushMicrotasks(2);
      const cvHtmlLocked = envPhoneMand.elements.get("modal-root").innerHTML;
      assert(
        cvHtmlLocked.includes('data-f="contact-verify-send"') && cvHtmlLocked.includes("Обязательный шаг"),
        "expected mandatory contactVerifyModal to reject cv-close while phoneVerified:false"
      );
      envPhoneMand.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(
        envPhoneMand.elements.get("modal-root").innerHTML.includes('data-f="contact-verify-send"'),
        "expected Escape keydown not to close mandatory contactVerifyModal"
      );

      // Сохранение номера вызывает /api/auth/phone/save напрямую (без OTP и без Telegram-бота)
      envPhoneMand.emitDoc("submit", {
        target: { closest: () => ({ dataset: { f: "contact-verify-send" }, elements: { contact: { value: "+7 (914) 222-33-44" } } }) },
        preventDefault() {}
      });
      await flushMicrotasks(15);
      assert(phoneSaveCalls.length === 1 && phoneSendCalls.length === 0, `expected direct /api/auth/phone/save without /phone/send, got save=${phoneSaveCalls.length}, send=${phoneSendCalls.length}`);
      assert(envPhoneMand.elements.get("modal-root").innerHTML === "", "expected mandatory phone modal to close after direct save");
      assert(tgUserMand && tgUserMand.phoneVerified === true, "expected user phoneVerified === true after /api/auth/phone/save");
    }

    // Если на бэкенде Telegram не настроен, кнопка «Продолжить через Telegram» остаётся в auth-модалке с подсказкой вместо ввода телефона
    const envTgOff = installGlobals({
      host: { backend: true },
      fetch: async (url) => ({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: async () => url === "/api/me"
          ? { user: null, providers: { local: true, phone: true, google: false, telegram: false } }
          : { ok: true, directions: [] }
      })
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    clickAction(envTgOff, { a: "auth-modal-open" });
    await flushMicrotasks(2);
    clickAction(envTgOff, { a: "auth-telegram-start" });
    await flushMicrotasks(3);
    const tgOffModal = envTgOff.elements.get("modal-root").innerHTML;
    assert(
      tgOffModal.includes('data-f="auth"') &&
      !tgOffModal.includes('data-f="contact-verify-send"') &&
      tgOffModal.includes("TELEGRAM_BOT_USERNAME"),
      "expected auth-telegram-start when unconfigured on backend to stay in auth modal with widget notice instead of opening phone verification"
    );

    // 19. ЮKassa API v3: редирект-пополнение без преждевременного начисления и возврат по ?payment_intent=
    const ykPosted = [];
    const envYk = installGlobals({
      host: { backend: true },
      fetch: async (url, opts) => {
        const method = (opts && opts.method) || "GET";
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: { id: 55, username: "yk_stu", displayName: "Оля ЮКасса", authProvider: "local" },
              providers: { local: true, phone: true },
              payments: { provider: "yookassa", yookassaEnabled: true, receiptEnabled: true }
            })
          };
        }
        if (url === "/api/payments/topup" && method === "POST") {
          const body = JSON.parse((opts && opts.body) || "{}");
          ykPosted.push(body);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              mode: "redirect",
              provider: "yookassa",
              intent: { id: "pi-yk-1", amountRub: body.amount, feeRub: 0, totalRub: body.amount, status: "pending" },
              confirmationUrl: "https://yoomoney.ru/checkout/yk-smoke-1"
            })
          };
        }
        if (url === "/api/docs") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ docs: { profile: { workspaceMode: "student" } } }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);

    clickAction(envYk, { a: "bal-open", amount: "1000" });
    await flushMicrotasks(3);
    const balYkHtml = envYk.elements.get("modal-root").innerHTML;
    assert(
      balYkHtml.includes('id="bal-receipt-email"') &&
      balYkHtml.includes("ЮKassa") &&
      balYkHtml.includes("54-ФЗ"),
      "expected balance modal in YooKassa mode to show 54-FZ email input when user lacks contact"
    );
    envYk.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "bal-custom" },
          elements: { amount: { value: "1000" }, receiptEmail: { value: "olya@ege.ru" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(10);
    assert(
      ykPosted.length === 1 &&
      ykPosted[0].amount === 1000 &&
      ykPosted[0].receiptEmail === "olya@ege.ru" &&
      globalThis.location.href === "https://yoomoney.ru/checkout/yk-smoke-1" &&
      !envYk.elements.get("top-balance-slot").innerHTML.includes("1 000"),
      "expected YooKassa topup submit to redirect without optimistically crediting local balance"
    );

    const envYkReturn = installGlobals({
      host: { backend: true },
      search: "?payment_intent=pi-yk-ret-1",
      fetch: async (url) => {
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: { id: 55, username: "yk_stu", displayName: "Оля ЮКасса", authProvider: "local", email: "olya@ege.ru" },
              providers: { local: true, phone: true },
              payments: { provider: "yookassa", yookassaEnabled: true, receiptEnabled: true }
            })
          };
        }
        if (url === "/api/payments/intents/pi-yk-ret-1") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              intent: { id: "pi-yk-ret-1", status: "succeeded", amountRub: 1000 },
              wallet: { balanceRub: 1000, initialPaid: true, planId: "trial5k" },
              creditedNow: true
            })
          };
        }
        if (url === "/api/docs") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ docs: { profile: { workspaceMode: "student" } } }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(14);
    assert(
      hasNum(envYkReturn.elements.get("top-balance-slot").innerHTML, "1 000") &&
      globalThis.location.search === "",
      "expected returning with ?payment_intent= to reconcile and update wallet balance"
    );

    const postedTutorApps = [];
    const envTutorApply = installGlobals({
      host: { backend: true },
      fetch: async (url, opts) => {
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ user: null, providers: { local: true, phone: true } })
          };
        }
        if (url === "/api/tutor-applications" && opts && opts.method === "POST") {
          const body = JSON.parse(opts.body);
          postedTutorApps.push(body);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              application: {
                id: "tapp-smoke-1",
                status: "new",
                name: body.name,
                subject: body.subject,
                subjectName: body.subjectName,
                rate: body.rate,
                contact: body.contact,
                source: body.source
              }
            })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(8);
    clickAction(envTutorApply, { a: "tutor-apply-open" });
    await flushMicrotasks(2);
    clickAction(envTutorApply, { a: "tutor-apply-step", step: "50" });
    clickAction(envTutorApply, { a: "tutor-apply-step", step: "50" });
    envTutorApply.elements.set("ta-name", { value: "Светлана Иванова" });
    envTutorApply.elements.set("ta-subj", { value: "bio" });
    envTutorApply.elements.set("ta-contact", { value: "@sveta_bio_ege" });
    envTutorApply.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tutor-apply" } }) }, preventDefault() {} });
    await flushMicrotasks(10);
    assert(
      postedTutorApps.length === 1 &&
      postedTutorApps[0].name === "Светлана Иванова" &&
      postedTutorApps[0].subject === "bio" &&
      postedTutorApps[0].subjectName === "Биология" &&
      postedTutorApps[0].rate === 1200 &&
      postedTutorApps[0].contact === "@sveta_bio_ege" &&
      postedTutorApps[0].source === "landing" &&
      !envTutorApply.elements.get("modal-root").innerHTML.trim() &&
      envTutorApply.elements.get("toast").innerHTML.includes("Анкета принята на проверку"),
      "expected backend landing tutor-apply form to POST /api/tutor-applications and display confirmation toast"
    );

    // 18. Продакшн-витрина без демо-данных (demoMode: false): пустой каталог и загрузка реальных анкет из GET /api/tutors
    const envNoDemoEmpty = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: null, demoMode: false, providers: { local: true, phone: true } }) };
        if (url.startsWith("/api/tutors")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [] }) };
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    assert(
      globalThis.EGE.tutors.LIST.length === 0,
      "expected EGE.tutors.LIST to start empty when EGE_HOST.demoMode === false"
    );
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envNoDemoEmpty, { a: "go", v: "market" });
    await flushMicrotasks(4);
    const noDemoMktHtml = envNoDemoEmpty.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.tutors.LIST.length === 0 &&
      noDemoMktHtml.includes('id="mkt-prod-empty"') &&
      noDemoMktHtml.includes("Анкет преподавателей пока нет") &&
      noDemoMktHtml.includes('href="/tutor?auth=register" class="btn soft sm" data-a="auth-register-open" data-role="tutor">Стать репетитором</a>') &&
      !noDemoMktHtml.includes('data-v="landing">Стать репетитором<') &&
      !noDemoMktHtml.includes("Анна Соколова") &&
      !noDemoMktHtml.includes("2 480"),
      "expected demoMode=false empty /api/tutors showcase to render #mkt-prod-empty with tutor registration CTA without demo tutors or 2 480 counter"
    );
    clickAction(envNoDemoEmpty, { a: "auth-register-open", role: "tutor" });
    await flushMicrotasks(2);
    assert(
      globalThis.location.href === "/tutor?auth=register",
      `expected clicking Стать репетитором from student showcase to redirect to /tutor?auth=register, got ${globalThis.location.href}`
    );
    clickAction(envNoDemoEmpty, { a: "go", v: "landing" });
    await flushMicrotasks(4);
    assert(
      !envNoDemoEmpty.elements.get("main").innerHTML.includes("2 480"),
      "expected demoMode=false landing view to avoid hardcoded 2 480 count"
    );

    const envNoDemoReal = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: null, demoMode: false, providers: { local: true, phone: true } }) };
        if (url.startsWith("/api/tutors")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              tutors: [{
                id: "tut-real-1",
                name: "Ирина Реальная",
                subject: "math",
                subjects: ["math"],
                city: "Москва",
                timezone: "UTC+3",
                price: 1500,
                marketPrice: 2000,
                verified: true,
                bumpedToday: true,
                rating: 4.95,
                reviewsCount: 7,
                slots: { "1": ["18:00"] }
              }]
            })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envNoDemoReal, { a: "go", v: "market" });
    await flushMicrotasks(4);
    const noDemoRealHtml = envNoDemoReal.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.tutors.LIST.length === 1 &&
      globalThis.EGE.tutors.LIST[0].id === "tut-real-1" &&
      noDemoRealHtml.includes("Ирина Реальная") &&
      noDemoRealHtml.includes("1 репетитор") &&
      !noDemoRealHtml.includes("Анна Соколова") &&
      !noDemoRealHtml.includes("Денис Ковалёв"),
      "expected demoMode=false showcase to render strictly real tutors from GET /api/tutors"
    );

    // 19. Канал SMS OTP и уведомление об авто-фоллбэке в SMS
    let sentSmsPayload = null;
    const envSmsOtp = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url, opts) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: null, demoMode: false, providers: { local: true, phone: true } }) };
        if (url === "/api/auth/phone/send") {
          sentSmsPayload = JSON.parse(opts.body);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              phone: "+7 (914) 210-05-77",
              digits: "79142100577",
              channel: sentSmsPayload.channel,
              channelName: "WhatsApp",
              delivered: true,
              deliveredChannel: "sms",
              deliveredChannelName: "SMS",
              deliveryProvider: "sms_ru",
              fallbackUsed: true,
              demoMode: false
            })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    clickAction(envSmsOtp, { a: "auth-modal-open" });
    await flushMicrotasks(2);
    clickAction(envSmsOtp, { a: "auth-channel", v: "sms" });
    await flushMicrotasks(2);
    assert(
      envSmsOtp.elements.get("modal-root").innerHTML.includes("Получить код по SMS"),
      "expected SMS button copy after picking sms auth-channel"
    );
    envSmsOtp.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: { phone: { value: "+7 (914) 210-05-77" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const smsOtpHtml = envSmsOtp.elements.get("modal-root").innerHTML;
    assert(
      sentSmsPayload &&
      sentSmsPayload.channel === "sms" &&
      smsOtpHtml.includes("Код в SMS") &&
      smsOtpHtml.includes("SMS с кодом"),
      "expected SMS OTP channel and fallback message in modal"
    );

    // 19b. Telegram Gateway live only -> defaults to Telegram and hides inactive WhatsApp/SMS switchers
    let sentTgPayload = null;
    const envTgOnly = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url, opts) => {
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: null,
              demoMode: false,
              providers: { local: true, phone: true },
              otpChannels: {
                wa: true,
                tg: true,
                sms: true,
                telegramGatewayLive: true,
                telegramBotLive: false,
                whatsappLive: false,
                smsLive: false,
                smsFallback: false
              }
            })
          };
        }
        if (url === "/api/auth/phone/send") {
          sentTgPayload = JSON.parse(opts.body);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              phone: "+7 (914) 210-88-99",
              digits: "79142108899",
              channel: sentTgPayload.channel,
              channelName: "Telegram",
              delivered: true,
              deliveredChannel: "tg",
              deliveredChannelName: "Telegram",
              deliveryProvider: "telegram_gateway",
              fallbackUsed: false,
              demoMode: false
            })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    clickAction(envTgOnly, { a: "auth-modal-open" });
    await flushMicrotasks(2);
    const tgAuthHtml = envTgOnly.elements.get("modal-root").innerHTML;
    assert(
      tgAuthHtml.includes("Получить код в Telegram") &&
      !tgAuthHtml.includes('data-a="auth-channel"'),
      "expected auth modal to default to Telegram and hide multi-channel switcher when only Telegram Gateway is live"
    );
    envTgOnly.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: { phone: { value: "+7 (914) 210-88-99" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const tgOtpHtml = envTgOnly.elements.get("modal-root").innerHTML;
    assert(
      sentTgPayload &&
      sentTgPayload.channel === "tg" &&
      tgOtpHtml.includes("Код в Telegram") &&
      tgOtpHtml.includes("Отправить снова") &&
      !tgOtpHtml.includes('data-a="cv-switch-channel"'),
      "expected Telegram-only OTP screen to send via tg and hide unavailable WhatsApp/SMS switch links"
    );

    // 19c. Бесплатный вход по номеру через своего Telegram-бота (botAuthRequired -> tg-bot deeplink)
    const envTgBotAuth = installGlobals({
      host: { backend: true, site: "student", demoMode: false },
      fetch: async (url) => {
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: null,
              demoMode: false,
              telegramBotUsername: "vektor_test_bot",
              providers: { local: true, phone: true, telegram: true },
              otpChannels: {
                wa: true,
                tg: true,
                sms: true,
                telegramGatewayLive: false,
                telegramBotLive: true,
                whatsappLive: false,
                smsLive: false,
                smsFallback: false
              }
            })
          };
        }
        if (url === "/api/auth/phone/send") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              phone: "+7 (914) 210-12-99",
              digits: "79142101299",
              channel: "tg",
              channelName: "Telegram",
              delivered: false,
              botAuthRequired: true,
              botAuthToken: "tok123",
              botAuthDeepLink: "https://t.me/vektor_test_bot?start=auth_tok123",
              botUsername: "vektor_test_bot",
              demoMode: false
            })
          };
        }
        if (String(url).startsWith("/api/auth/telegram/bot-session/")) {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, status: "pending" }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);
    clickAction(envTgBotAuth, { a: "auth-modal-open" });
    await flushMicrotasks(2);
    envTgBotAuth.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "auth" },
          elements: { phone: { value: "+7 (914) 210-12-99" } }
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const botAuthHtml = envTgBotAuth.elements.get("modal-root").innerHTML;
    assert(
      botAuthHtml.includes("https://t.me/vektor_test_bot?start=auth_tok123") &&
      botAuthHtml.includes("Открыть @vektor_test_bot в Telegram") &&
      botAuthHtml.includes("Ожидаем подтверждение в Telegram…"),
      "expected botAuthRequired response to open tg-bot verification sheet with deepLink"
    );
    clickAction(envTgBotAuth, { a: "cv-close" });

    // 20. Продакшн-кабинет преподавателя без демо-фикстур (demoMode: false): санитизация, пустые состояния, гидратация и выход
    // Сценарий A: гость /tutor с "грязным" localStorage (демо-заявки, демо-ученики, out-seed-1, Анна Соколова, телефон/карта)
    const dirtyTutorLs = JSON.stringify({
      published: false,
      bumpCount: 7,
      autoBump24h: true,
      calendarSync: { icsUrl: "/api/calendar/anna-sokolova.ics", busySlots: [], conflicts: [] },
      profile: {
        name: "Анна Соколова",
        headline: "Эксперт ЕГЭ и ОГЭ · Подготовка к медвузу",
        whatsapp: "+7 (914) 210-01-99",
        telegram: "@anna_sokolova_ege",
        education: "СВФУ им. М.К. Аммосова · Педагог-исследователь",
        expYears: 6,
        avgScore: 86,
        highScorers: 14,
        customSkills: "Задания ФИПИ 2027, №28 Генетика, разбор пробников, медвуз",
        bio: "Экспертная подготовка без шаблонов: разбираем задания ФИПИ, ловушки второй части и пишем пробники на 85+.",
        customBadges: ["Эксперт жюри ВсОШ", ""]
      },
      requests: [
        { id: "tc-req-1", studentName: "Алина С.", exam: "ЕГЭ", subjectName: "Биология", hour: "16:00", offerPrice: 1100, status: "pending" }
      ],
      students: [
        { id: "st-alina", name: "Алина С.", whatsapp: "+7 (914) 210-05-11", telegram: "@alina_bio", lessonsDone: 6 }
      ],
      payoutSettings: {
        method: "sbp",
        bank: "АЭБ (Алмазэргиэнбанк)",
        phone: "+7 (914) 210-01-99",
        card: "2200 7004 8210 4419",
        npdReceipt: true,
        inn: ""
      },
      payouts: [
        { id: "out-seed-1", amount: 4500, status: "succeeded", methodLabel: "СБП · АЭБ (Алмазэргиэнбанк)" }
      ]
    });
    const envTutorGuestProd = installGlobals({
      host: { backend: true, site: "tutor", demoMode: false },
      localStorage: { "vektor-ege:tutor-cabinet": dirtyTutorLs },
      fetch: async (url) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: null, demoMode: false, providers: { local: true, phone: true } }) };
        if (url.startsWith("/api/tutors")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [] }) };
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, directions: [], leads: [], bookings: [], events: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envTutorGuestProd, { a: "auth-guest" });
    await flushMicrotasks(4);
    const tcGuestWallet = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const tcGuestReqHtml = envTutorGuestProd.elements.get("main").innerHTML;
    const tcGuestModalHtml = envTutorGuestProd.elements.get("modal-root").innerHTML;
    assert(
      globalThis.EGE.views.tutorCabinet.pendingCount() === 0 &&
      tcGuestWallet.availableRub === 0 &&
      tcGuestWallet.escrowRub === 0 &&
      tcGuestModalHtml.includes("is-auth-sheet") &&
      tcGuestReqHtml.includes('class="land-page"') &&
      !tcGuestReqHtml.includes("Алина С.") &&
      !tcGuestReqHtml.includes("Анна Соколова") &&
      !tcGuestReqHtml.includes("Сбросить демо") &&
      !hasNum(tcGuestReqHtml, "4 500"),
      "expected Scenario A: guest /tutor in demoMode=false sanitizes dirty demo localStorage and opens auth modal instead of entering cabinet"
    );
    clickAction(envTutorGuestProd, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    const tcGuestCalHtml = envTutorGuestProd.elements.get("main").innerHTML;
    assert(
      (tcGuestCalHtml.includes('class="land-page"') || envTutorGuestProd.elements.get("modal-root").innerHTML.includes("is-auth-sheet")) &&
      !tcGuestCalHtml.includes("Алина С.") &&
      !tcGuestCalHtml.includes("79142100511") &&
      !tcGuestCalHtml.includes('data-a="tc-cal-import-sample"'),
      "expected Scenario A: guest calendar route remains behind auth gate without demo students or sample import"
    );
    clickAction(envTutorGuestProd, { a: "go", v: "fees" });
    await flushMicrotasks(2);
    const tcGuestFeesHtml = envTutorGuestProd.elements.get("main").innerHTML;
    assert(
      (tcGuestFeesHtml.includes('class="land-page"') || envTutorGuestProd.elements.get("modal-root").innerHTML.includes("is-auth-sheet")) &&
      !hasNum(tcGuestFeesHtml, "4 500") &&
      !tcGuestFeesHtml.includes("312"),
      "expected Scenario A: guest /fees route remains behind auth gate without demo balance or stats"
    );

    // Сценарий B: авторизованный преподаватель с пустым бэкендом (tutor: null, bookings: [], payouts: [])
    const prodTutorUser = { id: 701, username: "real_tutor_empty", displayName: "Ольга Борисова", role: "tutor" };
    const envTutorEmptySrv = installGlobals({
      host: { backend: true, site: "tutor", demoMode: false },
      fetch: async (url) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: prodTutorUser, demoMode: false, providers: { local: true, phone: true } }) };
        if (url === "/api/docs") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, docs: {} }) };
        if (url.startsWith("/api/market/state")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, authenticated: true, wallet: { balanceRub: 0, savedCards: [] }, bookings: [], contacts: {}, disputes: [], tutors: [], leads: [], directions: [], reviewsSummary: {} }) };
        if (url.startsWith("/api/tutor/summary")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              tutorId: null,
              tutor: null,
              tutorInn: "",
              npdVerified: false,
              earnedNetRub: 0,
              earned30dNetRub: 0,
              frozenNetRub: 0,
              withdrawnRub: 0,
              availableRub: 0,
              completedLessonsCount: 0,
              completedLessons30dCount: 0,
              minPayoutRub: 500,
              payouts: []
            })
          };
        }
        if (url.startsWith("/api/bookings")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, bookings: [] }) };
        if (url.startsWith("/api/leads")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, leads: [] }) };
        if (url === "/api/telegram/status") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, linked: false }) };
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [], directions: [], events: [], verifications: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(16);
    const tcEmptyReqHtml = envTutorEmptySrv.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.views.tutorCabinet.pendingCount() === 0 &&
      tcEmptyReqHtml.includes('id="tc-requests-empty"') &&
      !tcEmptyReqHtml.includes("Сбросить демо") &&
      !tcEmptyReqHtml.includes("Алина С.") &&
      !tcEmptyReqHtml.includes("Анна Соколова"),
      "expected Scenario B: authenticated empty tutor renders #tc-requests-empty without demo fixtures"
    );
    clickAction(envTutorEmptySrv, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(3);
    const tcEmptyCalHtml = envTutorEmptySrv.elements.get("main").innerHTML;
    assert(
      !tcEmptyCalHtml.includes("Алина С.") &&
      !tcEmptyCalHtml.includes('data-a="tc-cal-import-sample"') &&
      (tcEmptyCalHtml.includes("записанных учеников нет") || tcEmptyCalHtml.includes("проведённых уроков не было")),
      "expected Scenario B: empty server tutor calendar has no demo students and hides tc-cal-import-sample"
    );
    clickAction(envTutorEmptySrv, { a: "go", v: "fees" });
    await flushMicrotasks(3);
    const tcEmptyFeesHtml = envTutorEmptySrv.elements.get("main").innerHTML;
    assert(
      hasNum(tcEmptyFeesHtml, "0 ₽") &&
      tcEmptyFeesHtml.includes('id="tc-stats-empty"') &&
      !tcEmptyFeesHtml.includes("312") &&
      !tcEmptyFeesHtml.includes("4 500") &&
      !tcEmptyFeesHtml.includes("Сбросить демо"),
      "expected Scenario B: empty server tutor /fees shows 0 RUB, 0 lessons, #tc-stats-empty and no 312 demo views"
    );

    // Сценарий C + D: реальные данные с сервера (summary + scope=tutor), фильтрация студенческих броней mkt(), реальная модалка выплат, accept POST и resetSession на auth-logout
    const nowReal = new Date(Date.now() + 9 * 3600000);
    const pad2Real = (n) => String(n).padStart(2, "0");
    const todayIsoReal = `${nowReal.getUTCFullYear()}-${pad2Real(nowReal.getUTCMonth() + 1)}-${pad2Real(nowReal.getUTCDate())}`;
    const todayDowReal = nowReal.getUTCDay();
    let acceptedServerId = null;
    let logoutCalled = false;
    let srvTutorBks = [
      {
        id: "bk-srv-pend-1",
        tutorId: "tut-real-prof-9",
        tutorName: "Екатерина Соловьёва",
        studentUserId: 901,
        studentName: "Михаил С.",
        subject: "chem",
        subjectName: "Химия",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dayIso: todayIsoReal,
        slotDate: todayIsoReal,
        dow: todayDowReal,
        dayLabel: "Сегодня",
        hour: "16:00",
        offerPrice: 1400,
        counterPrice: null,
        finalPrice: null,
        tutorPrice: 1400,
        fee: 70,
        sbpFee: 14,
        payout: 1316,
        reserved: 1400,
        escrowStatus: "frozen",
        note: "Задача 34 ФИПИ",
        status: "pending",
        createdAt: nowReal.toISOString(),
        updatedAt: nowReal.toISOString()
      },
      {
        id: "bk-srv-acc-2",
        tutorId: "tut-real-prof-9",
        tutorName: "Екатерина Соловьёва",
        studentUserId: 902,
        studentName: "Ксения Л.",
        subject: "bio",
        subjectName: "Биология",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dayIso: todayIsoReal,
        slotDate: todayIsoReal,
        dow: todayDowReal,
        dayLabel: "Сегодня",
        hour: "18:00",
        offerPrice: 1200,
        counterPrice: 1200,
        finalPrice: 1200,
        tutorPrice: 1200,
        fee: 60,
        sbpFee: 12,
        payout: 1128,
        reserved: 1200,
        escrowStatus: "frozen",
        note: "Генетика вторая часть",
        status: "accepted",
        createdAt: nowReal.toISOString(),
        updatedAt: nowReal.toISOString()
      },
      {
        id: "bk-srv-comp-3",
        tutorId: "tut-real-prof-9",
        tutorName: "Екатерина Соловьёва",
        studentUserId: 903,
        studentName: "Артур Д.",
        subject: "bio",
        subjectName: "Биология",
        exam: "ЕГЭ",
        format: "Онлайн",
        city: "Якутск",
        timezone: "UTC+9",
        dayIso: todayIsoReal,
        slotDate: todayIsoReal,
        dow: todayDowReal,
        dayLabel: "Сегодня",
        hour: "12:00",
        offerPrice: 1000,
        counterPrice: 1000,
        finalPrice: 1000,
        tutorPrice: 1000,
        fee: 50,
        sbpFee: 10,
        payout: 940,
        reserved: 0,
        escrowStatus: "captured",
        note: "Митоз и мейоз",
        status: "completed",
        createdAt: nowReal.toISOString(),
        updatedAt: nowReal.toISOString()
      }
    ];
    const prodTutorRealUser = { id: 702, username: "solovyeva_chem", displayName: "Екатерина Соловьёва", role: "tutor" };
    const envTutorRealSrv = installGlobals({
      host: { backend: true, site: "tutor", demoMode: false },
      fetch: async (url) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: prodTutorRealUser, demoMode: false, providers: { local: true, phone: true } }) };
        if (url === "/api/docs") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, docs: {} }) };
        if (url.startsWith("/api/market/state")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              authenticated: true,
              wallet: { balanceRub: 5000, savedCards: [] },
              bookings: [{
                id: "stu-own-bk",
                tutorId: "tut-someone-else",
                tutorName: "Чужой Репетитор Для Себя",
                subjectName: "Английский",
                hour: "19:00",
                dayLabel: "Завтра",
                offerPrice: 1500,
                status: "pending"
              }],
              contacts: {},
              disputes: [],
              tutors: [],
              leads: [],
              directions: [],
              reviewsSummary: {}
            })
          };
        }
        if (url.startsWith("/api/tutor/summary")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              tutorId: "tut-real-prof-9",
              tutor: {
                id: "tut-real-prof-9",
                userId: 702,
                name: "Екатерина Соловьёва",
                fullName: "Екатерина Соловьёва",
                subject: "chem",
                subjects: ["chem", "bio"],
                exams: ["ЕГЭ"],
                formats: ["Онлайн"],
                city: "Якутск",
                timezone: "UTC+9",
                price: 1400,
                baseRateRub: 1400,
                marketPrice: 1800,
                headline: "Эксперт КИМ по химии",
                education: "МГУ",
                expYears: 7,
                verified: true,
                slots: { [String(todayDowReal)]: ["16:00", "18:00"] }
              },
              tutorInn: "",
              npdVerified: false,
              earnedNetRub: 3760,
              earned30dNetRub: 1880,
              frozenNetRub: 1128,
              withdrawnRub: 940,
              availableRub: 2820,
              completedLessonsCount: 4,
              completedLessons30dCount: 2,
              minPayoutRub: 500,
              payouts: [{
                id: "pay-srv-1",
                tutorId: "tut-real-prof-9",
                tutorName: "Екатерина Соловьёва",
                method: "sbp",
                amountRub: 940,
                npdReceipt: "NPD-2026-AB12",
                npdStatus: "demo",
                bank: "Сбербанк",
                destinationMasked: "+7 (914) ***-**-88",
                status: "succeeded",
                createdAt: nowReal.toISOString()
              }]
            })
          };
        }
        if (url.startsWith("/api/bookings?") && url.includes("scope=tutor")) {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, bookings: srvTutorBks }) };
        }
        const accM = /^\/api\/bookings\/([^/]+)\/accept$/.exec(url);
        if (accM) {
          acceptedServerId = accM[1];
          srvTutorBks = srvTutorBks.map((b) => (b.id === acceptedServerId ? Object.assign({}, b, { status: "accepted", finalPrice: b.offerPrice }) : b));
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, booking: srvTutorBks.find((b) => b.id === acceptedServerId) }) };
        }
        if (url === "/api/auth/logout") {
          logoutCalled = true;
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
        }
        if (url.startsWith("/api/leads")) return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, leads: [] }) };
        if (url === "/api/telegram/status") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, linked: false }) };
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [], directions: [], events: [], verifications: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(16);
    const tcRealWallet = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    const tcRealReqHtml = envTutorRealSrv.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.views.tutorCabinet.pendingCount() === 1 &&
      tcRealReqHtml.includes("Михаил С.") &&
      tcRealReqHtml.includes("Ксения Л.") &&
      tcRealReqHtml.includes("Артур Д.") &&
      !tcRealReqHtml.includes("Чужой Репетитор Для Себя") &&
      !tcRealReqHtml.includes("Заявка ученика (из каталога)") &&
      tcRealWallet.availableRub === 2820 &&
      tcRealWallet.escrowRub === 1128 &&
      hasNum(envTutorRealSrv.elements.get("side-foot").innerHTML, "2 820 ₽"),
      "expected Scenario C: authenticated real tutor hydrates requests, excludes own student mkt bookings, and shows real server wallet 2 820 RUB"
    );
    clickAction(envTutorRealSrv, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(3);
    clickAction(envTutorRealSrv, { a: "tc-day", dow: String(todayDowReal) });
    await flushMicrotasks(3);
    const tcRealCalHtml = envTutorRealSrv.elements.get("main").innerHTML;
    assert(
      tcRealCalHtml.includes("Ксения Л.") &&
      tcRealCalHtml.includes("Артур Д.") &&
      !tcRealCalHtml.includes("Алина С."),
      "expected Scenario C: calendar derives real students Ksenia L. & Artur D. without demo students"
    );
    clickAction(envTutorRealSrv, { a: "go", v: "fees" });
    await flushMicrotasks(3);
    const tcRealFeesHtml = envTutorRealSrv.elements.get("main").innerHTML;
    assert(
      hasNum(tcRealFeesHtml, "2 820 ₽") &&
      hasNum(tcRealFeesHtml, "1 128 ₽") &&
      hasNum(tcRealFeesHtml, "940 ₽") &&
      tcRealFeesHtml.includes("4") &&
      !tcRealFeesHtml.includes('id="tc-stats-empty"') &&
      !tcRealFeesHtml.includes("+7 (914) 210-01-99") &&
      !tcRealFeesHtml.includes("2200 7004 8210 4419"),
      "expected Scenario C: /fees shows real server summary numbers and non-demo payout target"
    );
    clickAction(envTutorRealSrv, { a: "tc-payout-open" });
    await flushMicrotasks(2);
    const tcRealPayModal = envTutorRealSrv.elements.get("modal-root").innerHTML;
    assert(
      tcRealPayModal.includes('id="tc-payout-title"') &&
      !tcRealPayModal.includes("+7 (914) 210-01-99") &&
      !tcRealPayModal.includes("2200 7004 8210 4419") &&
      !tcRealPayModal.includes('value="АЭБ (Алмазэргиэнбанк)" selected') &&
      tcRealPayModal.includes('value="Сбербанк" selected'),
      "expected Scenario C: payout modal contains no hardcoded demo phone, card, or selected demo bank"
    );
    clickAction(envTutorRealSrv, { a: "tc-payout-close" });
    await flushMicrotasks(2);
    clickAction(envTutorRealSrv, { a: "go", v: "tutor-requests" });
    await flushMicrotasks(2);
    clickAction(envTutorRealSrv, { a: "tc-req-accept", id: "bk-srv-pend-1" });
    await flushMicrotasks(12);
    assert(
      acceptedServerId === "bk-srv-pend-1" &&
      globalThis.EGE.views.tutorCabinet.pendingCount() === 0,
      "expected Scenario C: tc-req-accept dispatches POST /api/bookings/bk-srv-pend-1/accept and updates pendingCount"
    );

    // Сценарий D: auth-logout полностью сбрасывает данные реального преподавателя
    clickAction(envTutorRealSrv, { a: "auth-logout" });
    await flushMicrotasks(10);
    const tcAfterLogoutWallet = globalThis.EGE.views.tutorCabinet.getWalletSummary();
    assert(
      logoutCalled === true &&
      globalThis.EGE.views.tutorCabinet.pendingCount() === 0 &&
      tcAfterLogoutWallet.availableRub === 0 &&
      tcAfterLogoutWallet.escrowRub === 0 &&
      !envTutorRealSrv.lsMap["vektor-ege:tutor-cabinet"] &&
      !envTutorRealSrv.elements.get("main").innerHTML.includes("Михаил С.") &&
      !envTutorRealSrv.elements.get("main").innerHTML.includes("Екатерина Соловьёва"),
      "expected Scenario D: auth-logout resets tutorCabinet state, clears localStorage, and leaves zero real or demo data"
    );

    // БЛОК 21: Серверные формы обратной связи («Сообщить о баге» и «Сотрудничество») с '+' вложениями до 20 МБ
    const origFormData = globalThis.FormData;
    class MockFormData {
      constructor() { this.entries = []; }
      append(k, v) { this.entries.push([k, v]); }
      get(k) { const f = this.entries.find((e) => e[0] === k); return f ? f[1] : null; }
      getAll(k) { return this.entries.filter((e) => e[0] === k).map((e) => e[1]); }
    }
    globalThis.FormData = MockFormData;
    const fbSubmissions = [];
    const envFb = installGlobals({
      host: { backend: true, demoMode: true },
      fetch: async (url, opts) => {
        if (url === "/api/me") return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: null, demoMode: true, providers: { local: true, phone: true } }) };
        if (url === "/api/feedback") {
          fbSubmissions.push(opts && opts.body);
          const fd = opts && opts.body;
          const kind = fd && typeof fd.get === "function" ? fd.get("kind") : "bug";
          const filesCnt = fd && typeof fd.getAll === "function" ? fd.getAll("files").length : 0;
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, ticket: { id: "fb-test-" + fbSubmissions.length, kind, attachmentsCount: filesCnt } })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [], directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(10);

    // 21.1: Модалка «Сообщить о баге» с '+' выбором файлов, проверкой >20 МБ, удалением чипа и отправкой на POST /api/feedback
    clickAction(envFb, { a: "bug-site" });
    await flushMicrotasks(2);
    const bugInitHtml = envFb.elements.get("modal-root").innerHTML;
    assert(
      bugInitHtml.includes('id="bug-files"') &&
      bugInitHtml.includes("Добавить файлы") &&
      bugInitHtml.includes('id="bug-mailto"'),
      "expected bug modal to render '+' file attachment picker alongside #bug-mailto fallback"
    );

    const mockPng = { name: "screen.png", size: 20480, type: "image/png" };
    const mockPdf = { name: "report.pdf", size: 51200, type: "application/pdf" };
    const tooBigFile = { name: "huge.pdf", size: 21 * 1024 * 1024, type: "application/pdf" };
    envFb.emitDoc("change", { target: { id: "bug-files", files: [tooBigFile], value: "C:\\huge.pdf", dataset: {} } });
    await flushMicrotasks(2);
    assert(
      envFb.elements.get("modal-root").innerHTML.includes("20 МБ"),
      "expected >20 MB attachment to display inline size limit error"
    );

    envFb.emitDoc("change", { target: { id: "bug-files", files: [mockPng, mockPdf], value: "C:\\files", dataset: {} } });
    await flushMicrotasks(2);
    const bugWithFilesHtml = envFb.elements.get("modal-root").innerHTML;
    assert(
      bugWithFilesHtml.includes("screen.png") &&
      bugWithFilesHtml.includes("report.pdf") &&
      bugWithFilesHtml.includes('data-a="bug-file-remove"'),
      "expected bug modal to render file chips for PNG and PDF with remove buttons"
    );

    clickAction(envFb, { a: "bug-file-remove", i: "0" });
    await flushMicrotasks(2);
    assert(
      !envFb.elements.get("modal-root").innerHTML.includes("screen.png") &&
      envFb.elements.get("modal-root").innerHTML.includes("report.pdf"),
      "expected bug-file-remove to drop first attachment and keep PDF"
    );

    envFb.emitDoc("input", { target: { id: "bug-body", value: "Подробное описание бага для админки", dataset: {} } });
    envFb.emitDoc("input", { target: { id: "bug-contact", value: "@tester_qa", dataset: {} } });
    envFb.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bug-submit" } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    assert(
      fbSubmissions.length === 1 &&
      fbSubmissions[0].get("kind") === "bug" &&
      fbSubmissions[0].get("contact") === "@tester_qa" &&
      fbSubmissions[0].getAll("files").length === 1 &&
      envFb.elements.get("modal-root").innerHTML === "",
      "expected bug-submit to POST FormData to /api/feedback with 1 attachment and close modal"
    );

    // 21.2: Модалка «Сотрудничество» — форма + валидация + отправка с PDF
    clickAction(envFb, { a: "coop-open" });
    await flushMicrotasks(2);
    const coopInitHtml = envFb.elements.get("modal-root").innerHTML;
    assert(
      coopInitHtml.includes('id="coop-files"') &&
      coopInitHtml.includes('data-a="coop-to-apply"') &&
      coopInitHtml.includes('data-f="coop-submit"'),
      "expected coop modal to render feedback form, '+' file picker, and coop-to-apply button"
    );

    envFb.emitDoc("change", { target: { id: "coop-files", files: [mockPdf], value: "C:\\offer.pdf", dataset: {} } });
    envFb.emitDoc("input", { target: { id: "coop-name", value: "Школа ЕГЭ Плюс", dataset: {} } });
    envFb.emitDoc("input", { target: { id: "coop-contact", value: "partner@egeplus.ru", dataset: {} } });
    envFb.emitDoc("input", { target: { id: "coop-body", value: "Хотим подключить 10 преподавателей", dataset: {} } });
    envFb.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "coop-submit" } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    globalThis.FormData = origFormData;
    assert(
      fbSubmissions.length === 2 &&
      fbSubmissions[1].get("kind") === "cooperation" &&
      fbSubmissions[1].get("author_name") === "Школа ЕГЭ Плюс" &&
      fbSubmissions[1].get("contact") === "partner@egeplus.ru" &&
      fbSubmissions[1].getAll("files").length === 1 &&
      envFb.elements.get("modal-root").innerHTML === "",
      "expected coop-submit to POST FormData to /api/feedback with PDF attachment and close modal"
    );

    // БЛОК 22: Банковский возврат остатка кошелька (ЮKassa POST /api/payments/refunds) в окне «Баланс и пополнение»
    const refundPosts = [];
    const envRef = installGlobals({
      host: { backend: true, demoMode: true },
      fetch: async (url, opts) => {
        if (url === "/api/me") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: { id: 404, username: "stu_refund_ui", displayName: "Олег", role: "student" }, demoMode: true, providers: { local: true, phone: true } }) };
        }
        if (url === "/api/market/state") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, authenticated: true, wallet: { balanceRub: 2500, initialPaid: true, savedCards: [] }, bookings: [], contacts: {}, disputes: [], tutors: [], leads: [], directions: [], reviewsSummary: {} })
          };
        }
        if (url.startsWith("/api/payments/refunds") && (!opts || !opts.method || opts.method === "GET")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, refunds: [], refundableRub: 2500, wallet: { balanceRub: 2500 } })
          };
        }
        if (url === "/api/payments/refunds" && opts && opts.method === "POST") {
          const bodyObj = JSON.parse(String(opts.body || "{}"));
          refundPosts.push(bodyObj);
          const nextBal = Math.max(0, 2500 - Number(bodyObj.amount || 0));
          const created = { id: "ref-ui-1", amountRub: Number(bodyObj.amount || 0), method: "sbp", status: "requested" };
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, refund: created, refunds: [created], wallet: { balanceRub: nextBal } })
          };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, docs: {}, tutors: [], directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);

    clickAction(envRef, { a: "bal-open" });
    await flushMicrotasks(3);
    const balWithToggle = envRef.elements.get("modal-root").innerHTML;
    assert(balWithToggle.includes('data-a="bal-refund-toggle"'), "expected authenticated funded balance modal to render bal-refund-toggle button");

    clickAction(envRef, { a: "bal-refund-toggle" });
    await flushMicrotasks(6);
    const balRefundOpen = envRef.elements.get("modal-root").innerHTML;
    assert(
      balRefundOpen.includes('id="bal-refund-amount"') &&
      balRefundOpen.includes('id="bal-refund-reason"') &&
      balRefundOpen.includes('data-f="bal-refund"'),
      "expected bal-refund-toggle to open refund form inside balance modal"
    );

    envRef.emitDoc("input", { target: { id: "bal-refund-amount", value: "1000", dataset: {} } });
    envRef.emitDoc("input", { target: { id: "bal-refund-reason", value: "Завершил подготовку", dataset: {} } });
    envRef.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "bal-refund" } }) }, preventDefault() {} });
    await flushMicrotasks(8);
    const balAfterRefund = envRef.elements.get("modal-root").innerHTML;
    assert(
      refundPosts.length === 1 &&
      refundPosts[0].amount === 1000 &&
      refundPosts[0].reason === "Завершил подготовку" &&
      balAfterRefund.includes("ref-ui-1") &&
      hasNum(balAfterRefund, "1 500 ₽"),
      "expected bal-refund submit to call POST /api/payments/refunds, create ref-ui-1, and reduce balance to 1 500 RUB"
    );

    // БЛОК 23: Прямой URL /market (гостевой публичный каталог и авторизованный вход ученика)
    const envMktGuest = installGlobals({
      host: { backend: true, view: "market" },
      pathname: "/market",
      fetch: async (url) => {
        if (url === "/api/me") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, user: null, demoMode: true, providers: { local: true, phone: true } }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [], directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    const mktGuestMain = envMktGuest.elements.get("main").innerHTML;
    assert(
      mktGuestMain.includes('id="market-page"') &&
      mktGuestMain.includes('class="land-page is-market-page"') &&
      mktGuestMain.includes('id="mkt-q"') &&
      mktGuestMain.includes('href="/market" data-a="go" data-v="market" aria-current="page"') &&
      mktGuestMain.includes('class="land-footer is-minimal') &&
      !mktGuestMain.includes("land-hero-banner"),
      "expected guest /market entry to render standalone public market catalog without landing hero banner"
    );

    const envMktAuthed = installGlobals({
      host: { backend: true, view: "market" },
      pathname: "/market",
      fetch: async (url) => {
        if (url === "/api/me") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ user: { id: 405, username: "stu_market_entry", displayName: "Ира", role: "student" }, demoMode: false, providers: { local: true, phone: true } }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, docs: { profile: { workspaceMode: "student" } }, tutors: buildTestServerTutors(2), directions: [] }) };
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    const mktAuthedMain = envMktAuthed.elements.get("main").innerHTML;
    const mktAuthedSide = envMktAuthed.elements.get("side-nav").innerHTML;
    assert(
      mktAuthedMain.includes('id="land-market"') &&
      !mktAuthedMain.includes('data-a="mkt-exam"') &&
      mktAuthedMain.includes('data-a="filter-open"') &&
      !mktAuthedMain.includes("Поиск репетитора") &&
      !mktAuthedMain.includes("Ищи репетиторов ниже рынка") &&
      !mktAuthedMain.includes(">Витрина<") &&
      mktAuthedMain.includes('id="mkt-q"') &&
      !mktAuthedMain.includes('id="market-page"') &&
      mktAuthedSide.includes('id="side-nav-more-btn"') &&
      mktAuthedSide.includes("side-nav-more-btn is-active"),
      "expected authenticated /market entry to render in-app market view with active collapsed Ещё button and without top exam bar"
    );
    clickAction(envMktAuthed, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(
      envMktAuthed.elements.get("side-nav").innerHTML.includes('data-v="market" aria-current="page"'),
      "expected expanded Ещё sidebar list to mark Поиск aria-current=page"
    );
    clickAction(envMktAuthed, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);

    clickAction(envMktAuthed, { a: "filter-open" });
    await flushMicrotasks(2);
    const filterSheetWithExam = envMktAuthed.elements.get("modal-root").innerHTML;
    assert(
      filterSheetWithExam.includes('id="filter-modal-title"') &&
      filterSheetWithExam.includes('data-a="mkt-exam" data-v="all"') &&
      filterSheetWithExam.includes('data-a="mkt-exam" data-v="ЕГЭ"') &&
      filterSheetWithExam.includes('data-a="mkt-exam" data-v="ОГЭ"'),
      "expected Фильтры modal to keep Все / ЕГЭ / ОГЭ exam filter"
    );
    clickAction(envMktAuthed, { a: "mkt-exam", v: "ЕГЭ" });
    clickAction(envMktAuthed, { a: "filter-close" });
    await flushMicrotasks(2);
    const mktExamChipHtml = envMktAuthed.elements.get("main").innerHTML;
    assert(
      mktExamChipHtml.includes('data-a="mkt-reset-chip" data-k="exam"') &&
      mktExamChipHtml.includes("ЕГЭ ×"),
      "expected selecting ЕГЭ inside Фильтры to render removable ЕГЭ × chip in #mkt-quick-rail"
    );
    clickAction(envMktAuthed, { a: "mkt-reset-chip", k: "exam" });
    await flushMicrotasks(2);
    assert(
      !envMktAuthed.elements.get("main").innerHTML.includes('data-a="mkt-reset-chip" data-k="exam"'),
      "expected clicking ЕГЭ × chip to reset exam filter back to all"
    );

    const mktFirstTutorId = (globalThis.EGE && globalThis.EGE.tutors && globalThis.EGE.tutors.LIST && globalThis.EGE.tutors.LIST[0] && globalThis.EGE.tutors.LIST[0].id) || "";
    assert(mktFirstTutorId, "expected at least one demo tutor to open booking modal");
    clickAction(envMktAuthed, { a: "book-open", id: mktFirstTutorId });
    await flushMicrotasks(2);
    const bookModalWithClose = envMktAuthed.elements.get("modal-root").innerHTML;
    assert(
      bookModalWithClose.includes('class="icon-btn sm sheet-close-btn"') &&
      bookModalWithClose.includes('data-a="book-close"'),
      "expected booking modal to render desktop .sheet-close-btn[data-a='book-close'] button"
    );
    clickAction(envMktAuthed, { a: "book-close" });
    await flushMicrotasks(2);
    assert(envMktAuthed.elements.get("modal-root").innerHTML === "", "expected clicking book-close to dismiss booking modal");
    const mktSheetCss = readFileText("frontend/styles/marketplace.css");
    assert(
      mktSheetCss.includes(".sheet-close-btn {") &&
      mktSheetCss.includes(".sheet-modal > .sheet-grabber-zone { display: none; }"),
      "expected marketplace.css to define .sheet-close-btn and hide mobile grabber on desktop"
    );

    // БЛОК 24: 5 вкладок ученика (Учёба, Общение, Поиск, Календарь, Профиль), Справочник в «Учёбе», чат-центр и плавающий кружок мини-мессенджера
    const chatTid = "booking:bk-chat-1";
    const chatTidUnpaid = "booking:bk-chat-2";
    const chatMessagesStore = {
      [chatTid]: [
        {
          id: "msg-init-1",
          threadId: chatTid,
          bookingId: "bk-chat-1",
          tutorId: "tut-sokolova",
          senderRole: "tutor",
          senderName: "Анна Соколова",
          body: "Здравствуйте! Удобно ли вам начать в среду в 18:00?",
          readByStudent: false,
          readByTutor: true,
          createdAt: "2026-11-24T09:00:00Z"
        }
      ],
      [chatTidUnpaid]: []
    };
    let chatUnreadStu = 1;
    let chatReadCalled = false;
    let tmPatchUrl = "";
    const chatBooking = {
      id: "bk-chat-1",
      tutorId: "tut-sokolova",
      tutorName: "Анна Соколова",
      subjectName: "Биология",
      offerPrice: 1400,
      hour: "18:00",
      dayLabel: "Ср",
      slotDate: "2026-11-25",
      status: "accepted",
      escrowStatus: "frozen",
      reservedRub: 1400,
      telemostUrl: "https://telemost.yandex.ru/j/777888999",
      createdAt: "2026-11-24T08:50:00Z"
    };
    const chatBookingUnpaid = {
      id: "bk-chat-2",
      tutorId: "tut-volkov",
      tutorName: "Дмитрий Волков",
      subjectName: "Физика",
      offerPrice: 2300,
      hour: "17:00",
      dayLabel: "Пт",
      slotDate: "2026-11-27",
      status: "accepted",
      escrowStatus: "none",
      reservedRub: 0,
      telemostUrl: "https://telemost.yandex.ru/j/777888999",
      createdAt: "2026-11-24T08:40:00Z"
    };
    const mkJsonRes = (obj, status = 200) => ({
      ok: status >= 200 && status < 300,
      status,
      headers: { get: () => "application/json" },
      json: async () => obj
    });
    const envChat = installGlobals({
      host: { backend: true, demoMode: true },
      fetch: async (url, init) => {
        const method = String((init && init.method) || "GET").toUpperCase();
        if (url === "/api/me") {
          return mkJsonRes({
            user: { id: 901, username: "stu_chat_ui", displayName: "Алина", role: "student" },
            demoMode: true,
            providers: { local: true, phone: true }
          });
        }
        if (url === "/api/docs") {
          return mkJsonRes({
            docs: {
              profile: { name: "Алина", exists: true, targets: { bio: 86, chem: 82, rus: 88 } },
              plan: { checked: [] },
              progress: { results: [] },
              essays: [],
              market: { bookings: [chatBooking, chatBookingUnpaid], balance: 2000, walletBalanceRub: 2000 }
            }
          });
        }
        if (url === "/api/wallet") {
          return mkJsonRes({ ok: true, wallet: { balanceRub: 2000, frozenRub: 1400, savedCards: [], ledger: [] } });
        }
        if (url === "/api/bookings?scope=student") {
          return mkJsonRes({ ok: true, bookings: [chatBooking, chatBookingUnpaid] });
        }
        if (url === "/api/market/state") {
          return mkJsonRes({ ok: true, authenticated: true, bookings: [chatBooking, chatBookingUnpaid], wallet: { balanceRub: 2000, frozenRub: 1400 } });
        }
        if (url.startsWith("/api/chats") && method === "GET" && !url.includes("/messages")) {
          const list = chatMessagesStore[chatTid];
          const last = list[list.length - 1];
          const uList = chatMessagesStore[chatTidUnpaid] || [];
          const uLast = uList[uList.length - 1];
          return mkJsonRes({
            ok: true,
            unreadTotal: chatUnreadStu,
            threads: [
              {
                threadId: chatTid,
                bookingId: "bk-chat-1",
                tutorId: "tut-sokolova",
                counterpartName: "Анна Соколова",
                subjectName: "Биология",
                priceRub: 1400,
                slotLabel: "Ср · 18:00",
                slotDate: "2026-11-25",
                dayLabel: "Ср",
                hour: "18:00",
                escrowStatus: "frozen",
                reservedRub: 1400,
                status: "accepted",
                telemostUrl: chatBooking.telemostUrl,
                lastMessage: last.body,
                lastSenderRole: last.senderRole,
                lastAt: last.createdAt,
                messageCount: list.length,
                unreadCount: chatUnreadStu
              },
              {
                threadId: chatTidUnpaid,
                bookingId: "bk-chat-2",
                tutorId: "tut-volkov",
                counterpartName: "Дмитрий Волков",
                subjectName: "Физика",
                priceRub: 2300,
                slotLabel: "Пт · 17:00",
                slotDate: "2026-11-27",
                dayLabel: "Пт",
                hour: "17:00",
                escrowStatus: "none",
                reservedRub: 0,
                status: "accepted",
                telemostUrl: chatBookingUnpaid.telemostUrl,
                lastMessage: uLast ? uLast.body : "",
                lastSenderRole: uLast ? uLast.senderRole : "student",
                lastAt: uLast ? uLast.createdAt : chatBookingUnpaid.createdAt,
                messageCount: uList.length,
                unreadCount: 0
              }
            ]
          });
        }
        if (url.includes("/remind-lesson") && method === "POST") {
          const payload = JSON.parse((init && init.body) || "{}");
          const tgtTid = url.includes(encodeURIComponent(chatTidUnpaid)) ? chatTidUnpaid : chatTid;
          const remMsg = {
            id: "msg-rem-" + ((chatMessagesStore[tgtTid] || []).length + 1),
            threadId: tgtTid,
            bookingId: tgtTid === chatTidUnpaid ? "bk-chat-2" : "bk-chat-1",
            tutorId: tgtTid === chatTidUnpaid ? "tut-volkov" : "tut-sokolova",
            senderRole: "student",
            senderName: "Алина",
            body: String(payload.body || "🔔 Напоминание об уроке"),
            attachments: [],
            readByStudent: true,
            readByTutor: false,
            createdAt: "2026-11-24T09:06:00Z"
          };
          chatMessagesStore[tgtTid].push(remMsg);
          return mkJsonRes({
            ok: true,
            threadId: tgtTid,
            message: remMsg,
            notified: {
              deliveredChannels: ["telegram", "whatsapp"],
              queuedInPlatform: true,
              summary: "Уведомление от ученика отправлено преподавателю через платформу (Telegram / WhatsApp)"
            }
          });
        }
        if (url.includes("/messages")) {
          const tgtTid = url.includes(encodeURIComponent(chatTidUnpaid)) || url.includes(chatTidUnpaid) ? chatTidUnpaid : chatTid;
          if (method === "POST") {
            const rawBody = init && init.body;
            const isFd = rawBody && typeof rawBody.get === "function";
            const msgBody = isFd ? String(rawBody.get("body") || "") : String(JSON.parse(rawBody || "{}").body || "");
            const rawFiles = isFd && typeof rawBody.getAll === "function" ? rawBody.getAll("files") : [];
            const atts = rawFiles.map((f, idx) => {
              const fname = String((f && f.name) || ("file-" + (idx + 1)));
              const ctype = String((f && f.type) || "application/octet-stream");
              const isImg = ctype.indexOf("image/") === 0 || /\.(jpe?g|png|webp|gif)$/i.test(fname);
              const aid = "att-mock-" + (idx + 1);
              return {
                id: aid,
                filename: fname,
                contentType: ctype,
                sizeBytes: Number((f && f.size) || 512),
                isImage: isImg,
                url: isImg
                  ? "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
                  : `/api/chats/${encodeURIComponent(tgtTid)}/files/${aid}`
              };
            });
            const newMsg = {
              id: "msg-new-" + (chatMessagesStore[tgtTid].length + 1),
              threadId: tgtTid,
              bookingId: tgtTid === chatTidUnpaid ? "bk-chat-2" : "bk-chat-1",
              tutorId: tgtTid === chatTidUnpaid ? "tut-volkov" : "tut-sokolova",
              senderRole: "student",
              senderName: "Алина",
              body: msgBody,
              attachments: atts,
              readByStudent: true,
              readByTutor: false,
              createdAt: "2026-11-24T09:05:00Z"
            };
            chatMessagesStore[tgtTid].push(newMsg);
            chatUnreadStu = 0;
            return mkJsonRes({ ok: true, threadId: tgtTid, message: newMsg });
          }
          return mkJsonRes({ ok: true, threadId: tgtTid, messages: chatMessagesStore[tgtTid] || [] });
        }
        if (url.includes("/telemost") && method === "PATCH") {
          const payload = JSON.parse((init && init.body) || "{}");
          tmPatchUrl = String(payload.url || "");
          chatBooking.telemostUrl = tmPatchUrl;
          chatBookingUnpaid.telemostUrl = tmPatchUrl;
          return mkJsonRes({ ok: true, booking: { id: "bk-chat-1", telemostUrl: tmPatchUrl } });
        }
        if (url.includes("/read") && method === "POST") {
          chatReadCalled = true;
          chatUnreadStu = 0;
          return mkJsonRes({ ok: true, threadId: chatTid, updated: 1 });
        }
        if (url.includes("/api/courses/run-python") && method === "POST") {
          const payload = JSON.parse((init && init.body) || "{}");
          const tcList = Array.isArray(payload.tests) ? payload.tests : [];
          return mkJsonRes({
            ok: true,
            passed: tcList.length,
            total: tcList.length,
            error: null,
            results: tcList.map((t, i) => ({
              index: i + 1,
              hidden: !!t.hidden,
              passed: true,
              timeMs: 12,
              stdin: t.hidden ? null : t.stdin,
              expected: t.hidden ? null : t.expected,
              actual: t.hidden ? null : String(t.expected || "").trim(),
              error: null
            }))
          });
        }
        return mkJsonRes({ ok: true, tutors: [], directions: [], events: [] });
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);

    const navOrder = ["Общение", "ИИ", "Поиск", "Курсы", "Календарь"];
    const deskNavOrder = ["Календарь", "Общение", "Ещё"];
    const chatSideHtml = envChat.elements.get("side-nav").innerHTML;
    const chatTabHtml = envChat.elements.get("tabbar").innerHTML;
    assert(!chatSideHtml.includes("Учёба") && !chatSideHtml.includes('data-v="tests"') && !chatSideHtml.includes('data-v="teacher-agent"'), "expected Учёба and ИИ link removed from student desktop unified sidebar");
    assert(!chatTabHtml.includes("Учёба") && !chatTabHtml.includes('data-v="tests"'), "expected Учёба removed from student mobile tabbar");
    for (let i = 0; i < deskNavOrder.length - 1; i++) {
      assert(
        chatSideHtml.indexOf(deskNavOrder[i]) !== -1 && chatSideHtml.indexOf(deskNavOrder[i]) < chatSideHtml.indexOf(deskNavOrder[i + 1]),
        `expected desktop unified sidebar order ${deskNavOrder[i]} before ${deskNavOrder[i + 1]}`
      );
    }
    for (let i = 0; i < navOrder.length - 1; i++) {
      assert(
        chatTabHtml.indexOf(navOrder[i]) !== -1 && chatTabHtml.indexOf(navOrder[i]) < chatTabHtml.indexOf(navOrder[i + 1]),
        `expected mobile tabbar order ${navOrder[i]} before ${navOrder[i + 1]}`
      );
    }

    // Проверка редиректа устаревшего роута tests в «Курсы» (#tutor-courses) без пункта «Учёба» и контекстного бара
    clickAction(envChat, { a: "go", v: "home" });
    await flushMicrotasks(4);
    clickAction(envChat, { a: "go", v: "tests" });
    await flushMicrotasks(4);
    const learnSubjectsHtml = envChat.elements.get("main").innerHTML;
    const learnTabbarHtml = envChat.elements.get("tabbar").innerHTML;
    const learnSideHtml = envChat.elements.get("side-nav").innerHTML;
    assert(
      !learnSubjectsHtml.includes("learn-head-seg") &&
      !learnSubjectsHtml.includes("Предметы и тесты") &&
      learnSubjectsHtml.includes('id="ta-course-builder"') &&
      learnSubjectsHtml.includes("Русский язык · ЕГЭ") &&
      !learnTabbarHtml.includes('data-a="learn-tab"') &&
      !learnTabbarHtml.includes('data-a="learn-back"') &&
      !learnTabbarHtml.includes("Учёба") &&
      learnTabbarHtml.includes('data-a="go" data-v="tutor-courses"') &&
      !learnSideHtml.includes("side-learn-sub") &&
      !learnSideHtml.includes('data-tab="courses"') &&
      !learnSideHtml.includes("Учёба") &&
      learnSideHtml.includes("side-nav-more-btn is-active"),
      "expected legacy tests route to redirect to unified #ta-course-builder without Учёба or nested sub-nav"
    );
    clickAction(envChat, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(
      envChat.elements.get("side-nav").innerHTML.includes('data-a="go" data-v="tutor-courses" aria-current="page"'),
      "expected expanded Ещё sidebar list to highlight Курсы on tests redirect"
    );
    clickAction(envChat, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    clickAction(envChat, { a: "learn-tab", tab: "courses" });
    await flushMicrotasks(4);
    const coursesCatalogHtml = envChat.elements.get("main").innerHTML;
    assert(
      coursesCatalogHtml.includes('id="ta-course-builder"') &&
      coursesCatalogHtml.includes("Русский язык · ЕГЭ") &&
      coursesCatalogHtml.includes("Математика (профиль) · ЕГЭ") &&
      coursesCatalogHtml.includes("Биология · ЕГЭ") &&
      coursesCatalogHtml.includes("Химия · ЕГЭ") &&
      coursesCatalogHtml.includes("ЕГЭ и ОГЭ / Русский язык") &&
      !coursesCatalogHtml.includes('data-a="ta-course-form-toggle"') &&
      !coursesCatalogHtml.includes("Черновики ("),
      "expected learn-tab=courses to redirect to unified #ta-course-builder with migrated EGE courses and student-clean catalog"
    );
    clickAction(envChat, { a: "ta-course-cat", v: "exam" });
    await flushMicrotasks(2);
    const examCoursesHtml = envChat.elements.get("main").innerHTML;
    assert(
      examCoursesHtml.includes("Русский язык · ЕГЭ") &&
      examCoursesHtml.includes("Биология · ЕГЭ") &&
      !examCoursesHtml.includes("Анализ данных"),
      "expected exam category filter in unified courses catalog to keep EGE courses only"
    );
    clickAction(envChat, { a: "ta-course-filter-reset" });
    await flushMicrotasks(2);

    // Открытие перенесённого курса «Русский язык · ЕГЭ» в режиме ученика + прохождение разных форматов (single, input, multi, gaps, classify, punct)
    clickAction(envChat, { a: "ta-course-select", id: "rus-ege" });
    await flushMicrotasks(4);
    const rusSyllabusHtml = envChat.elements.get("main").innerHTML;
    assert(
      rusSyllabusHtml.includes("Русский язык · ЕГЭ") &&
      rusSyllabusHtml.includes("0/99 шагов · 0/11 тем · 0%") &&
      rusSyllabusHtml.includes("Культура речи и языковые нормы") &&
      rusSyllabusHtml.includes("Орфография") &&
      rusSyllabusHtml.includes("Пунктуация") &&
      rusSyllabusHtml.includes("← Все курсы") &&
      !rusSyllabusHtml.includes("← Вернуться в редактор"),
      "expected migrated rus-ege course to open in student mode with 99 steps across 3 modules and 11 topics"
    );

    // Тема «rus-udareniya»: теория + single + multi + input
    clickAction(envChat, { a: "ta-topic-open", topicId: "rus-udareniya" });
    await flushMicrotasks(2);
    assert(
      envChat.elements.get("main").innerHTML.includes("Формат задания 4 и 3 базовых правила") &&
      !envChat.elements.get("main").innerHTML.includes("← Вернуться в редактор"),
      "expected topic 1 theory step to open cleanly without editor controls"
    );
    clickAction(envChat, { a: "ta-topic-step-next" });
    await flushMicrotasks(2);
    let pkMatch = /data-pkey="([^"]+)"/.exec(envChat.elements.get("main").innerHTML);
    assert(pkMatch, "expected pkey for rus-udareniya single step");
    clickAction(envChat, { a: "ta-prev-pick", pkey: pkMatch[1], idx: "1" });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected single step in rus-udareniya to pass");

    clickAction(envChat, { a: "ta-topic-step-pick", idx: "3" });
    await flushMicrotasks(2);
    pkMatch = /data-pkey="([^"]+)"/.exec(envChat.elements.get("main").innerHTML);
    assert(pkMatch, "expected pkey for rus-udareniya multi step");
    for (const i of ["0", "2", "3"]) clickAction(envChat, { a: "ta-prev-pick", pkey: pkMatch[1], idx: i });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected multi step in rus-udareniya to pass");

    clickAction(envChat, { a: "ta-topic-step-pick", idx: "5" });
    await flushMicrotasks(2);
    pkMatch = /data-pkey="([^"]+)"/.exec(envChat.elements.get("main").innerHTML);
    assert(pkMatch, "expected pkey for rus-udareniya input step");
    globalThis.EGE.views.teacherAgent.onInput("красивее", "", { taInput: "prevInput", pkey: pkMatch[1] });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected input step in rus-udareniya to accept красивее");

    // Тема «rus-korni»: пропуски (gaps) и сортировка (classify)
    clickAction(envChat, { a: "ta-topic-close" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "ta-topic-open", topicId: "rus-korni" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "ta-topic-step-pick", idx: "1" });
    await flushMicrotasks(2);
    const gapsHtml = envChat.elements.get("main").innerHTML;
    pkMatch = /data-pkey="([^"]+)"/.exec(gapsHtml);
    assert(pkMatch && gapsHtml.includes("crs-gaps-text") && gapsHtml.includes('data-a="ta-prev-gap-chip"'), "expected rus-korni gaps step rendered");
    for (const v of ["а", "и", "а", "о"]) clickAction(envChat, { a: "ta-prev-gap-chip", pkey: pkMatch[1], val: v });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected gaps step in rus-korni to pass");

    clickAction(envChat, { a: "ta-topic-step-pick", idx: "3" });
    await flushMicrotasks(2);
    pkMatch = /data-pkey="([^"]+)"/.exec(envChat.elements.get("main").innerHTML);
    assert(pkMatch, "expected pkey for rus-korni classify step");
    [["0", "1"], ["1", "0"], ["2", "1"], ["3", "1"], ["4", "0"]].forEach(([r, v]) => {
      clickAction(envChat, { a: "ta-prev-classify", pkey: pkMatch[1], row: r, val: v });
    });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected classify step in rus-korni to pass");

    // Тема «rus-zapyatye-16»: запятые (punct)
    clickAction(envChat, { a: "ta-topic-close" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "ta-topic-open", topicId: "rus-zapyatye-16" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "ta-topic-step-pick", idx: "1" });
    await flushMicrotasks(2);
    const punctHtml = envChat.elements.get("main").innerHTML;
    pkMatch = /data-pkey="([^"]+)"/.exec(punctHtml);
    assert(pkMatch && punctHtml.includes("crs-punct-text") && punctHtml.includes('data-a="ta-prev-punct"'), "expected rus-zapyatye-16 punct step rendered");
    for (const n of ["1", "2", "4"]) clickAction(envChat, { a: "ta-prev-punct", pkey: pkMatch[1], num: n });
    clickAction(envChat, { a: "ta-prev-check", pkey: pkMatch[1] });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected punct step in rus-zapyatye-16 to pass");

    clickAction(envChat, { a: "ta-topic-close" });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("/99 шагов"), "expected course progress updated after passing steps");
    clickAction(envChat, { a: "ta-course-back" });
    await flushMicrotasks(2);
    assert(envChat.elements.get("main").innerHTML.includes("Русский язык · ЕГЭ"), "expected ta-course-back to return to unified courses catalog");

    clickAction(envChat, { a: "learn-tab", tab: "guide" });
    await flushMicrotasks(4);
    const fallbackLearnHtml = envChat.elements.get("main").innerHTML;
    assert(
      !fallbackLearnHtml.includes('id="guide-q"') &&
      !fallbackLearnHtml.includes("Справочник") &&
      !fallbackLearnHtml.includes("learn-subj-bar") &&
      fallbackLearnHtml.includes('id="ta-course-builder"'),
      "expected learn-tab=guide fallback to Курсы (#ta-course-builder)"
    );
    clickAction(envChat, { a: "go", v: "home" });
    await flushMicrotasks(4);
    assert(
      envChat.elements.get("main").innerHTML.includes("tc-tg-rail") && !envChat.elements.get("main").innerHTML.includes("comm-head-seg") &&
      envChat.elements.get("tabbar").innerHTML.includes("Общение"),
      "expected return to Общение"
    );
    const studyCssTxt = readFileText("frontend/styles/study.css");
    assert(
      studyCssTxt.includes(".learn-subj-switch") &&
      studyCssTxt.includes("flex-wrap: nowrap") &&
      studyCssTxt.includes("overflow-x: auto"),
      "expected horizontal single-row scrolling styles on .learn-subj-switch in study.css"
    );

    // Проверка «Календарь» (study)
    clickAction(envChat, { a: "go", v: "study" });
    await flushMicrotasks(4);
    const studyCalHtml = envChat.elements.get("main").innerHTML;
    assert(
      studyCalHtml.includes('id="study-week-strip"') &&
      !studyCalHtml.includes("Календарь занятий") &&
      !studyCalHtml.includes('<div class="eyebrow">Календарь</div>'),
      "expected Календарь tab (study) to render #study-week-strip without redundant Календарь занятий header"
    );

    // Проверка «Общение» (Telegram-rail: Все чаты, Отклики, Избранное, Непрочитанные; на «Общение» — сумма N)
    clickAction(envChat, { a: "go", v: "home" });
    await flushMicrotasks(4);
    const commDefaultHtml = envChat.elements.get("main").innerHTML;
    const sideCommHtml = envChat.elements.get("side-nav").innerHTML;
    const tabCommHtml = envChat.elements.get("tabbar").innerHTML;
    assert(
      commDefaultHtml.includes('id="tc-tg-shell"') &&
      commDefaultHtml.includes("tc-tg-rail") &&
      !commDefaultHtml.includes("comm-head-seg") &&
      !commDefaultHtml.includes("Общение ·") &&
      !commDefaultHtml.includes("Чаты с преподавателями, отклики") &&
      !commDefaultHtml.includes('data-tab="all"') &&
      commDefaultHtml.includes('data-tab="chats"') &&
      commDefaultHtml.includes('data-tab="bids"') &&
      commDefaultHtml.includes('data-tab="fav"') &&
      commDefaultHtml.includes('data-tab="unread"') &&
      commDefaultHtml.includes("Все чаты") &&
      commDefaultHtml.includes("Отклики") &&
      commDefaultHtml.includes("Избранное") &&
      commDefaultHtml.includes("Непрочитанные") &&
      commDefaultHtml.includes(">1<") &&
      commDefaultHtml.includes(">2<") &&
      commDefaultHtml.includes('id="comm-chat-workspace"') &&
      sideCommHtml.includes('data-v="home"') &&
      sideCommHtml.includes(">3<") &&
      tabCommHtml.includes(">3<"),
      "expected Общение to show Telegram-style 4 folders (Все чаты, Отклики, Избранное, Непрочитанные) with badges 1 and 2 and display sum 3 on Общение nav"
    );
    clickAction(envChat, { a: "comm-tab", tab: "bids" });
    await flushMicrotasks(4);
    const commBidsHtml = envChat.elements.get("main").innerHTML;
    assert(
      commBidsHtml.includes('id="home-bids-section"') &&
      commBidsHtml.includes("Мои отклики преподавателям") &&
      !commBidsHtml.includes("Отклики и ответы") &&
      commBidsHtml.includes('data-a="mc-open-thread" data-mc-mode="page"'),
      "expected Общение -> Отклики to render #home-bids-section and Написать в чат buttons"
    );

    // Проверка плавающего кружка мини-мессенджера #mini-chat-dock
    const dockEl = envChat.elements.get("mini-chat-dock");
    assert(
      dockEl.hidden === false &&
      dockEl.innerHTML.includes("mc-fab") &&
      dockEl.innerHTML.includes("mc-fab-badge"),
      "expected #mini-chat-dock to be visible with circular .mc-fab and unread badge"
    );
    clickAction(envChat, { a: "mc-toggle" });
    await flushMicrotasks(6);
    assert(
      dockEl.innerHTML.includes("mc-panel") &&
      dockEl.innerHTML.includes("Анна Соколова"),
      "expected mc-toggle to open floating .mc-panel with thread list"
    );
    clickAction(envChat, { a: "mc-open-thread", threadId: chatTid, bookingId: "bk-chat-1" });
    await flushMicrotasks(8);
    assert(
      chatReadCalled &&
      dockEl.innerHTML.includes("Удобно ли вам начать в среду") &&
      dockEl.innerHTML.includes('data-f="mc-send"') &&
      dockEl.innerHTML.includes('class="mc-attach-btn" for="mc-files"'),
      "expected mc-open-thread to load thread messages, mark read, and render + attach button & #mc-send composer"
    );
    assert(
      globalThis.EGE.ui.ICONS.chat.includes("H8l-5 4V6") &&
      globalThis.EGE.ui.ICONS.send.includes("5.4 4.8 20.4 12 5.4 19.2") &&
      Boolean(globalThis.EGE.ui.ICONS.file),
      "expected symmetric chat/send icons and file icon in EGE.ui.ICONS"
    );
    envChat.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "mc-send", threadId: chatTid },
          querySelector: () => ({ value: "Добрый день! Готов заниматься." })
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    assert(
      dockEl.innerHTML.includes("Добрый день! Готов заниматься.") &&
      dockEl.innerHTML.includes('data-receipt="sent"') &&
      dockEl.innerHTML.includes('title="Отправлено"'),
      "expected mc-send submit to append sent bubble inside #mini-chat-dock with single checkmark"
    );
    globalThis.EGE.views.messenger.onRealtimeEvent({
      eventType: "chat.read",
      payload: { threadId: chatTid, readerRole: "tutor", updated: 1 }
    });
    await flushMicrotasks(2);
    assert(
      dockEl.innerHTML.includes('data-receipt="read"') &&
      dockEl.innerHTML.includes('title="Прочитано"') &&
      !dockEl.innerHTML.includes('data-receipt="sent"'),
      "expected chat.read realtime event from tutor to flip student #mini-chat-dock checkmark to double Прочитано"
    );

    // Вложения в мини-мессенджере: '+' выбор фото + PDF -> удаление PDF -> отправка фото без текста -> просмотр в лайтбоксе
    globalThis.FormData = MockFormData;
    const chatPngFile = { name: "task_photo.png", type: "image/png", size: 2048 };
    const chatPdfFile = { name: "notes.pdf", type: "application/pdf", size: 4096 };
    envChat.emitDoc("change", { target: { id: "mc-files", files: [chatPngFile, chatPdfFile], value: "C:\\task_photo.png", dataset: {} } });
    await flushMicrotasks(4);
    const pendingDockHtml = dockEl.innerHTML;
    assert(
      pendingDockHtml.includes("mc-pending-bar") &&
      pendingDockHtml.includes("notes.pdf") &&
      pendingDockHtml.includes('data-a="mc-file-remove"'),
      "expected #mc-files change to queue selected files into .mc-pending-bar"
    );
    const pdfRmMatches = [...pendingDockHtml.matchAll(/data-a="mc-file-remove" data-fid="([^"]+)"/g)];
    assert(pdfRmMatches.length === 2, "expected 2 queued chat attachment remove buttons");
    clickAction(envChat, { a: "mc-file-remove", fid: pdfRmMatches[1][1] });
    await flushMicrotasks(2);
    assert(
      !dockEl.innerHTML.includes("notes.pdf"),
      "expected mc-file-remove to drop notes.pdf and keep queued photo"
    );
    envChat.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "mc-send", threadId: chatTid },
          querySelector: () => ({ value: "" })
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    globalThis.FormData = origFormData;
    assert(
      dockEl.innerHTML.includes('class="mc-att-photo"') &&
      dockEl.innerHTML.includes('data-a="mc-photo-open"'),
      "expected empty-text photo upload to render inline .mc-att-photo bubble"
    );
    const photoOpenMatch = /data-a="mc-photo-open" data-src="([^"]+)" data-name="([^"]+)"/.exec(dockEl.innerHTML);
    assert(photoOpenMatch, "expected mc-photo-open button metadata");
    clickAction(envChat, { a: "mc-photo-open", src: photoOpenMatch[1], name: photoOpenMatch[2] });
    await flushMicrotasks(2);
    assert(
      dockEl.innerHTML.includes('class="mc-lightbox"'),
      "expected mc-photo-open to render fullscreen .mc-lightbox preview"
    );
    clickAction(envChat, { a: "mc-photo-close" });
    await flushMicrotasks(2);
    assert(
      !dockEl.innerHTML.includes('class="mc-lightbox"'),
      "expected mc-photo-close to dismiss .mc-lightbox preview"
    );
    assert(
      dockEl.innerHTML.includes("mc-lesson-bar") &&
      dockEl.innerHTML.includes("Ближайший урок") &&
      dockEl.innerHTML.includes("mc-pay-pill is-paid") &&
      dockEl.innerHTML.includes("Оплачен"),
      "expected paid thread to display Ближайший урок and green Оплачен status pill"
    );

    // Неоплаченный диалог: Не оплачен + оранжевая кнопка Пополнить 300 ₽ + стартовые подсказки исчезают после первого сообщения
    clickAction(envChat, { a: "mc-open-thread", threadId: chatTidUnpaid, bookingId: "bk-chat-2" });
    await flushMicrotasks(8);
    assert(
      dockEl.innerHTML.includes("mc-lesson-bar is-unpaid") &&
      dockEl.innerHTML.includes("mc-pay-pill is-unpaid") &&
      dockEl.innerHTML.includes("Не оплачен") &&
      dockEl.innerHTML.includes("mc-topup-btn") &&
      hasNum(dockEl.innerHTML, "Пополнить 300 ₽") &&
      dockEl.innerHTML.includes('data-a="mc-quick-reply"') &&
      dockEl.innerHTML.includes("Подойдёт ли время?") &&
      dockEl.innerHTML.includes('data-a="mc-remind-lesson"'),
      "expected unpaid thread to show Ближайший урок, Не оплачен badge, orange Пополнить CTA, starter quick-reply pills, and Напомнить об уроке chip"
    );
    clickAction(envChat, { a: "bal-open", amount: "300", reason: "Пополнение для оплаты ближайшего урока" });
    await flushMicrotasks(2);
    assert(
      envChat.elements.get("modal-root").innerHTML.includes("Пополнение для оплаты ближайшего урока"),
      "expected clicking orange Пополнить button to open balanceModal with lesson reason"
    );
    clickAction(envChat, { a: "bal-close" });
    await flushMicrotasks(2);

    clickAction(envChat, { a: "mc-remind-lesson", threadId: chatTidUnpaid });
    await flushMicrotasks(8);
    assert(
      dockEl.innerHTML.includes("Напоминание об уроке") &&
      dockEl.innerHTML.includes("mc-notice-bar") &&
      dockEl.innerHTML.includes("Уведомление от ученика отправлено преподавателю через платформу") &&
      !dockEl.innerHTML.includes('data-a="mc-quick-reply"') &&
      !dockEl.innerHTML.includes("Подойдёт ли время?") &&
      dockEl.innerHTML.includes('data-a="mc-remind-lesson"'),
      "expected mc-remind-lesson to append reminder message, hide starter quick-reply pills, keep remind button, and show platform confirmation"
    );
    assert(
      globalThis.EGE.views.messenger.listThreads()[0].threadId === chatTidUnpaid,
      "expected unpaid thread with newer lesson reminder (09:06) to sort to top ahead of earlier thread (09:05)"
    );
    clickAction(envChat, { a: "mc-notice-close" });
    await flushMicrotasks(2);

    clickAction(envChat, { a: "mc-open-thread", threadId: chatTid, bookingId: "bk-chat-1" });
    await flushMicrotasks(8);

    clickAction(envChat, { a: "mc-close" });
    await flushMicrotasks(2);
    assert(
      !dockEl.innerHTML.includes("mc-panel") &&
      dockEl.innerHTML.includes("mc-fab") &&
      !dockEl.innerHTML.includes("mc-fab-badge"),
      "expected mc-close to collapse .mc-panel, keep circular .mc-fab visible, and clear unread badge"
    );

    clickAction(envChat, { a: "comm-tab", tab: "chats" });
    await flushMicrotasks(6);
    const commChatsHtml = envChat.elements.get("main").innerHTML;
    const sideAfterReadHtml = envChat.elements.get("side-nav").innerHTML;
    const tabAfterReadHtml = envChat.elements.get("tabbar").innerHTML;
    assert(
      commChatsHtml.includes('id="comm-chat-workspace"') &&
      commChatsHtml.includes("data-mc-key=") &&
      commChatsHtml.includes("data-msg-count=") &&
      commChatsHtml.includes("has-active-thread") &&
      commChatsHtml.includes("comm-mobile-rail") &&
      commChatsHtml.includes("comm-mobile-back") &&
      commChatsHtml.includes("Анна С.") &&
      commChatsHtml.includes("Дмитрий В.") &&
      commChatsHtml.includes("Добрый день! Готов заниматься.") &&
      !commChatsHtml.includes(">+1<") &&
      !commChatsHtml.includes('class="tc-tg-badge num">') &&
      commChatsHtml.includes('class="tc-tg-badge num is-accent">2<') &&
      sideAfterReadHtml.includes(">2<") &&
      tabAfterReadHtml.includes(">2<") &&
      commChatsHtml.includes('data-a="mc-open-bid-profile"') &&
      commChatsHtml.includes("comm-head-profile-btn") &&
      commChatsHtml.includes("mc-tm-edit-btn") &&
      commChatsHtml.includes("Сменить ссылку") &&
      commChatsHtml.indexOf("mc-tm-edit-btn") < commChatsHtml.indexOf("mc-tm-btn"),
      "expected Общение -> Чаты to render #comm-chat-workspace, clickable profile header, Сменить ссылку left of Телемост, and sum badge 2"
    );

    clickAction(envChat, { a: "mc-tm-edit", threadId: chatTid, bookingId: "bk-chat-1" });
    await flushMicrotasks(2);
    assert(
      envChat.elements.get("main").innerHTML.includes("mc-tm-editor") &&
      envChat.elements.get("main").innerHTML.includes('data-f="mc-tm-save"'),
      "expected mc-tm-edit to open inline video link editor in .mc-lesson-bar"
    );
    envChat.emitDoc("submit", {
      target: {
        closest: () => ({
          dataset: { f: "mc-tm-save", threadId: chatTid, bookingId: "bk-chat-1" },
          querySelector: () => ({ value: "https://zoom.us/j/9876543210" })
        })
      },
      preventDefault() {}
    });
    await flushMicrotasks(8);
    const zoomChatHtml = envChat.elements.get("main").innerHTML;
    assert(
      tmPatchUrl === "https://zoom.us/j/9876543210" &&
      zoomChatHtml.includes('href="https://zoom.us/j/9876543210"') &&
      zoomChatHtml.includes(">Zoom<") &&
      zoomChatHtml.includes("mc-notice-bar"),
      "expected saving Zoom link in chat to patch backend, update button label to Zoom, and show confirmation banner"
    );
    clickAction(envChat, { a: "mc-tm-edit", threadId: chatTid, bookingId: "bk-chat-1" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "mc-tm-gen", threadId: chatTid, bookingId: "bk-chat-1" });
    await flushMicrotasks(8);
    assert(
      tmPatchUrl.startsWith("https://telemost.yandex.ru/j/") &&
      envChat.elements.get("main").innerHTML.includes(">Телемост<"),
      "expected mc-tm-gen to generate a new Yandex Telemost URL and switch button back to Телемост"
    );

    globalThis.EGE.views.messenger.onRealtimeEvent({
      id: "rt-tm-stu-1",
      eventType: "market.telemost.updated",
      payload: {
        bookingId: "bk-chat-1",
        threadId: chatTid,
        tutorId: "tut-sokolova",
        studentUserId: 901,
        changedByRole: "tutor",
        changedByName: "Анна Соколова",
        providerLabel: "Google Meet",
        actionLabel: "Войти в Google Meet",
        telemostUrl: "https://meet.google.com/new-room-abc"
      }
    });
    await flushMicrotasks(4);
    const tmToastHtml = envChat.elements.get("toast").innerHTML;
    assert(
      tmToastHtml.includes("toast-action-link") &&
      tmToastHtml.includes("Войти в Google Meet") &&
      tmToastHtml.includes('href="https://meet.google.com/new-room-abc"') &&
      envChat.elements.get("main").innerHTML.includes('href="https://meet.google.com/new-room-abc"'),
      "expected counterpart market.telemost.updated to show toast join link and update active thread URL"
    );
    clickAction(envChat, { a: "notif-open" });
    await flushMicrotasks(2);
    const tmNotifModalHtml = envChat.elements.get("modal-root").innerHTML;
    assert(
      tmNotifModalHtml.includes("notif-join-btn") &&
      tmNotifModalHtml.includes("Войти в Google Meet") &&
      tmNotifModalHtml.includes('href="https://meet.google.com/new-room-abc"') &&
      tmNotifModalHtml.includes("Анна Соколова"),
      "expected bell notification inbox to include clickable join button for updated meeting link"
    );
    clickAction(envChat, { a: "notif-close" });
    await flushMicrotasks(2);
    const notifsCountAfterTm = Number(envChat.elements.get("top-notifs-cnt").textContent) || 0;
    globalThis.EGE.views.messenger.onRealtimeEvent({
      id: "rt-tm-self-1",
      eventType: "market.telemost.updated",
      payload: {
        bookingId: "bk-chat-1",
        threadId: chatTid,
        tutorId: "tut-sokolova",
        studentUserId: 901,
        changedByRole: "student",
        changedByName: "Алина",
        providerLabel: "Zoom",
        actionLabel: "Войти в Zoom",
        telemostUrl: "https://zoom.us/j/1122334455"
      }
    });
    await flushMicrotasks(2);
    assert(
      !envChat.elements.get("toast").innerHTML.includes("https://zoom.us/j/1122334455") &&
      (Number(envChat.elements.get("top-notifs-cnt").textContent) || 0) === notifsCountAfterTm,
      "expected self-originated market.telemost.updated not to create toast or duplicate bell alert"
    );

    clickAction(envChat, { a: "mc-open-bid-profile", bookingId: "bk-chat-2", tutorId: "tut-volkov" });
    await flushMicrotasks(6);
    const bidsJumpHtml = envChat.elements.get("main").innerHTML;
    assert(
      bidsJumpHtml.includes('data-tab="bids" role="tab" aria-selected="true"') &&
      bidsJumpHtml.includes('id="home-bids-section"') &&
      bidsJumpHtml.includes('is-bid-highlighted" data-tutor-id="tut-volkov" data-booking-id="bk-chat-2"') &&
      !bidsJumpHtml.includes('is-bid-highlighted" data-tutor-id="tut-sokolova"'),
      "expected mc-open-bid-profile to switch to Отклики and highlight only bk-chat-2 once"
    );
    clickAction(envChat, { a: "comm-tab", tab: "chats" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "comm-tab", tab: "bids" });
    await flushMicrotasks(4);
    assert(
      !envChat.elements.get("main").innerHTML.includes("is-bid-highlighted"),
      "expected switching away and back to Отклики not to replay one-time highlight"
    );

    // Проверка выбора предметов в Профиле (внутри Редактировать) и динамической фильтрации в «Учёбе»
    clickAction(envChat, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    assert(!envChat.elements.get("main").innerHTML.includes('id="pf-t-chem"'), "expected collapsed student profile to hide target score fields before clicking Редактировать");
    clickAction(envChat, { a: "pf-account-edit" });
    await flushMicrotasks(2);
    clickAction(envChat, { a: "pf-subj-toggle", sid: "chem" });
    clickAction(envChat, { a: "pf-subj-toggle", sid: "math" });
    await flushMicrotasks(2);
    const profPickedHtml = envChat.elements.get("main").innerHTML;
    assert(
      profPickedHtml.includes('id="pf-t-math"') &&
      !profPickedHtml.includes('id="pf-t-chem"') &&
      profPickedHtml.includes('class="stu-notch-grid"') &&
      profPickedHtml.includes('<fieldset class="stu-notch-field">') &&
      profPickedHtml.includes('<legend><label for="pf-t-math">Математика</label></legend>') &&
      profPickedHtml.includes('class="stu-notch-input num"'),
      "expected toggling profile subjects to update target score fields dynamically inside #pf-account-edit-form"
    );
    envChat.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "pf-account-edit" }, elements: { name: { value: "Анна" } } }) }, preventDefault() {} });
    await flushMicrotasks(6);
    clickAction(envChat, { a: "go", v: "tests" });
    await flushMicrotasks(4);
    const filteredTestsHtml = envChat.elements.get("main").innerHTML;
    const filteredSideSubjsHtml = envChat.elements.get("side-subjects").innerHTML;
    assert(
      filteredTestsHtml.includes('id="ta-course-builder"') &&
      envChat.elements.get("side-subjects-wrap").hidden === true &&
      filteredSideSubjsHtml === "",
      "expected go('tests') to redirect to #ta-course-builder while sidebar subjects stay hidden"
    );
    clickAction(envChat, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    clickAction(envChat, { a: "pf-account-edit" });
    await flushMicrotasks(2);
    const reopenedProfHtml = envChat.elements.get("main").innerHTML;
    assert(
      reopenedProfHtml.includes('id="pf-t-math"') &&
      !reopenedProfHtml.includes('id="pf-t-chem"'),
      "expected saved prep subjects (Математика on, Химия off) to persist when reopening profile editor"
    );

    // Проверка отображения linkedProviders и ссылки mode=link без data-a="pf-link-google"
    const envLinkedOAuth = installGlobals({
      host: { backend: true },
      fetch: async (url) => {
        const resJson = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
        if (url === "/api/me") {
          return resJson({
            user: {
              id: 404,
              username: "alex_local",
              displayName: "Александр",
              email: "alex@gmail.com",
              authProvider: "local",
              role: "student",
              linkedProviders: {
                local: { connected: true },
                phone: { connected: false },
                google: { connected: true, email: "alex@gmail.com" },
                telegram: { connected: true, username: "alex_tg", botLinked: false }
              }
            },
            providers: { local: true, phone: true, google: true, telegram: false }
          });
        }
        if (url === "/api/docs") return resJson({ docs: { profile: { name: "Александр", contactVerified: true, phone: "+79142100511" } } });
        if (url === "/api/telegram/status") return resJson({ ok: true, linked: false, binding: null });
        if (url === "/api/tutors?limit=200") return resJson({ ok: true, tutors: [] });
        if (url === "/api/market/state") return resJson({ ok: true, wallet: { balanceRub: 0 }, bookings: [], notifications: [] });
        if (url.indexOf("/api/chats") === 0) return resJson({ ok: true, chats: [], unreadTotal: 0 });
        return resJson({ ok: true });
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envLinkedOAuth, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    const linkedProfHtml = envLinkedOAuth.elements.get("main").innerHTML;
    assert(
      linkedProfHtml.includes("alex@gmail.com") &&
      linkedProfHtml.includes("@alex_tg") &&
      linkedProfHtml.includes("Привязан ✓") &&
      !linkedProfHtml.includes("Привязать Google") &&
      !linkedProfHtml.includes("Привязать Telegram"),
      "expected profile with linkedProviders google+telegram to show Привязан ✓ instead of link buttons"
    );

    const envUnlinkedGoogleHref = installGlobals({
      host: { backend: true },
      fetch: async (url) => {
        const resJson = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
        if (url === "/api/me") {
          return resJson({
            user: {
              id: 405,
              username: "phone_u",
              displayName: "Мария",
              authProvider: "phone",
              role: "student",
              linkedProviders: {
                local: { connected: false },
                phone: { connected: true },
                google: { connected: false, email: "" },
                telegram: { connected: false, username: "", botLinked: false }
              }
            },
            providers: { local: true, phone: true, google: true, telegram: false }
          });
        }
        if (url === "/api/docs") return resJson({ docs: { profile: { name: "Мария", contactVerified: true, phone: "+79142100512" } } });
        if (url === "/api/telegram/status") return resJson({ ok: true, linked: false, binding: null });
        if (url === "/api/tutors?limit=200") return resJson({ ok: true, tutors: [] });
        if (url === "/api/market/state") return resJson({ ok: true, wallet: { balanceRub: 0 }, bookings: [], notifications: [] });
        if (url.indexOf("/api/chats") === 0) return resJson({ ok: true, chats: [], unreadTotal: 0 });
        return resJson({ ok: true });
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    clickAction(envUnlinkedGoogleHref, { a: "go", v: "profile" });
    await flushMicrotasks(4);
    const unlinkedProfHtml = envUnlinkedGoogleHref.elements.get("main").innerHTML;
    assert(
      unlinkedProfHtml.includes('href="/api/auth/google/start?mode=link&role=student&next=') &&
      unlinkedProfHtml.includes(">Привязать Google</a>") &&
      !unlinkedProfHtml.includes('data-a="pf-link-google"'),
      "expected server Google link anchor without data-a interception"
    );

    // Проверка интерфейса ИИ-помощника преподавателя (/teacher-agent + виджет в календаре)
    const taTutorCabState = buildTestTutorCabinetMarketState();
    const envTeacherAgent = installGlobals({
      host: { backend: true, demoMode: false, site: "tutor", view: "teacher-agent" },
      fetch: async (url) => {
        const resJson = (status, body) => ({ ok: status >= 200 && status < 300, status, headers: { get: () => "application/json" }, json: async () => body });
        if (url === "/api/me") {
          return resJson(200, { ok: true, user: { id: 88, username: "ta_tutor", displayName: "Анна Соколова", role: "tutor", phone: "+79142100521" }, providers: { local: true, phone: true } });
        }
        if (url === "/api/docs") {
          return resJson(200, { ok: true, docs: { profile: { name: "Анна Соколова", role: "tutor", workspaceMode: "tutor", city: "Москва", timezone: "UTC+3" } } });
        }
        if (url.startsWith("/api/tutors")) return resJson(200, { ok: true, tutors: taTutorCabState.profiles });
        if (url.startsWith("/api/market/state")) {
          return resJson(200, { ok: true, authenticated: true, wallet: { balanceRub: 0, savedCards: [] }, bookings: [], contacts: {}, disputes: [], tutors: taTutorCabState.profiles, leads: [], directions: [], reviewsSummary: {} });
        }
        if (url.startsWith("/api/tutor/summary")) return resJson(200, taTutorCabState);
        if (url.startsWith("/api/tutor/profiles")) return resJson(200, { ok: true, profiles: taTutorCabState.profiles });
        if (url.startsWith("/api/bookings")) return resJson(200, { ok: true, bookings: taTutorCabState.bookings });
        if (url.startsWith("/api/teacher-agent/")) return resJson(503, { ok: false, error: "offline" });
        return resJson(200, { ok: true });
      }
    });
    loadScripts(dataScripts);
    vmRun(readFileText("frontend/app.js"), "frontend/app.js");
    await flushMicrotasks(12);
    if (globalThis.EGE && globalThis.EGE.views && globalThis.EGE.views.tutorCabinet && typeof globalThis.EGE.views.tutorCabinet.hydrateFromBackend === "function") {
      await globalThis.EGE.views.tutorCabinet.hydrateFromBackend({ force: true });
      await flushMicrotasks(6);
    }
    globalThis.fetch = undefined;
    assert(typeof globalThis.EGE.views.teacherAgent === "object", "expected EGE.views.teacherAgent loaded");
    const taHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taHtml.includes('id="ta-workspace"') &&
      taHtml.includes("Помощник преподавателя вуза") &&
      taHtml.includes('id="ta-mode-seg"') &&
      taHtml.includes('placeholder="Спросите что угодно, @ для команд"') &&
      taHtml.includes('id="ta-sql-file"') &&
      !taHtml.includes('accept="image/*,.sql,.txt,.md,.csv"') &&
      taHtml.includes("multiple") &&
      taHtml.includes("Чат") &&
      taHtml.includes("Работа") &&
      taHtml.includes('class="ta-welcome-logo"') &&
      taHtml.includes('id="ta-welcome-logo-grad"') &&
      taHtml.includes("С возвращением, Анна. Чем помочь сегодня?") &&
      !taHtml.includes('class="ta-welcome-ico"') &&
      !taHtml.includes('class="ta-welcome-sub"') &&
      taHtml.includes("GigaChat 3") &&
      taHtml.includes('id="ta-chat-input"') &&
      !taHtml.includes("Что сегодня?") &&
      !taHtml.includes("Стенд 02.12") &&
      !taHtml.includes('data-a="ta-perm-menu-toggle"'),
      "expected minimal open-canvas Чат without top header card, quick prompts, or Turbo button"
    );
    globalThis.EGE.views.teacherAgent.onInput("@", "ta-chat-input", { taInput: "chatInput" });
    await flushMicrotasks(1);
    const taMentionHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taMentionHtml.includes('id="ta-mention-popover"') &&
      taMentionHtml.includes("Расписание") &&
      taMentionHtml.includes("@расписание") &&
      taMentionHtml.includes("Поиск") &&
      taMentionHtml.includes("@поиск") &&
      taMentionHtml.includes("Задание") &&
      taMentionHtml.includes("@задание"),
      "expected @ mention popover with Русские команды Расписание, Поиск, Задание"
    );
    clickAction(envTeacherAgent, { a: "ta-mention-pick", token: "@расписание" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-mention-popover"') &&
      globalThis.EGE.views.teacherAgent._state.chatInput === "@расписание ",
      "expected picking Расписание from @ menu to insert @расписание  and close popover"
    );
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const taSchedReplyHtml = envTeacherAgent.elements.get("main").innerHTML;
    const taSchedLastBubble = taSchedReplyHtml.slice(taSchedReplyHtml.lastIndexOf('class="ta-msg is-assistant"'));
    assert(
      taSchedReplyHtml.includes("ta-rich-sched") &&
      taSchedReplyHtml.includes("ta-sched-weeks is-dual") &&
      taSchedReplyHtml.includes("Эта неделя") &&
      taSchedReplyHtml.includes("Следующая неделя") &&
      taSchedReplyHtml.includes("ta-sched-main") &&
      taSchedReplyHtml.includes("Пара ·") &&
      taSchedReplyHtml.includes("Открыть календарь") &&
      !taSchedLastBubble.includes('class="ta-msg-body"') &&
      !taSchedLastBubble.includes("get_schedule") &&
      !taSchedLastBubble.includes("@расписание") &&
      !taSchedLastBubble.includes('class="ta-cmd-pill'),
      "expected @расписание to render compact 2-week structured schedule card without duplicate text body or internal tool/command badges"
    );
    globalThis.EGE.views.teacherAgent.onInput("@поиск ", "ta-chat-input", { taInput: "chatInput" });
    await flushMicrotasks(1);
    const searchHintHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      searchHintHtml.includes('id="ta-cmd-hint"') &&
      searchHintHtml.includes('data-cmd-hint="search"') &&
      searchHintHtml.includes("Умный поиск по всей системе (RAG)") &&
      searchHintHtml.includes("@поиск найди задачи по математическому анализу Соколовского") &&
      searchHintHtml.includes('data-a="ta-cmd-hint-close"') &&
      searchHintHtml.includes('data-a="ta-cmd-hint-example"'),
      "expected typing @поиск to render system-wide RAG hint card with close button and natural-language examples"
    );
    clickAction(envTeacherAgent, { a: "ta-cmd-hint-close" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-cmd-hint"'),
      "expected clicking × on @поиск hint card to dismiss it"
    );
    globalThis.EGE.views.teacherAgent.onInput("@поиск SQL JOIN", "ta-chat-input", { taInput: "chatInput" });
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const searchOutHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      searchOutHtml.includes("@поиск SQL JOIN") &&
      searchOutHtml.includes("ta-rag-card") &&
      searchOutHtml.includes("ta-req-box") &&
      searchOutHtml.includes("SQL JOIN"),
      "expected @поиск query to appear in chat with structured .ta-rag-card and .ta-req-box results"
    );
    // No frontend regex preview hijacking when typing natural text
    globalThis.EGE.views.teacherAgent.onInput("что у меня сегодня", "ta-chat-input", { taInput: "chatInput" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-auto-cmd-bar"'),
      "expected typing natural query NOT to show regex auto-command preview bar (MCP selects tools server-side)"
    );
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const autoSchedHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      autoSchedHtml.includes("что у меня сегодня") &&
      autoSchedHtml.includes("ta-rich-sched") &&
      !autoSchedHtml.includes('class="ta-cmd-pill') &&
      globalThis.EGE.views.teacherAgent._state.chatMessages.slice(-1)[0].triggeredCommand === "@расписание" &&
      autoSchedHtml.includes('id="ta-chat-log" data-chat-key="chat:') &&
      autoSchedHtml.includes('data-msg-count='),
      "expected offline natural 'что у меня сегодня' fallback to render schedule card without command pill and keep chat scroll metadata"
    );
    // Offline natural @поиск fallback with document+section requirements + conditional smart proposal
    globalThis.EGE.views.teacherAgent.onInput("Что требуется для практики по JOIN у ИС-21?", "ta-chat-input", { taInput: "chatInput" });
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const autoSearchHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.views.teacherAgent._state.chatMessages.slice(-1)[0].triggeredCommand === "@поиск" &&
      autoSearchHtml.includes("ta-req-box") &&
      autoSearchHtml.includes("ta-rag-more") &&
      autoSearchHtml.includes("Материалы по теме") &&
      autoSearchHtml.includes("Методические указания по курсу") &&
      autoSearchHtml.includes("Практика 4") &&
      autoSearchHtml.includes("ta-proposal-card is-enrichment is-collapsed") &&
      autoSearchHtml.includes('data-a="ta-prop-toggle"') &&
      autoSearchHtml.includes("Только в «Материалы»"),
      "expected offline natural requirements query fallback to render citation, collapsed materials list, and collapsed enrichment proposal"
    );
    {
      const enrichMsgIdx = String(globalThis.EGE.views.teacherAgent._state.chatMessages.length - 1);
      clickAction(envTeacherAgent, { a: "ta-prop-toggle", msgIdx: enrichMsgIdx });
      await flushMicrotasks(1);
      const expandedPropHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        expandedPropHtml.includes("ta-proposal-card is-enrichment\"") &&
        expandedPropHtml.includes("Свернуть"),
        "expected clicking Настроить (ta-prop-toggle) on search_enrichment card to expand it"
      );
      clickAction(envTeacherAgent, { a: "ta-prop-toggle", msgIdx: enrichMsgIdx });
      await flushMicrotasks(1);
    }
    globalThis.EGE.views.teacherAgent.onInput("@задание ", "ta-chat-input", { taInput: "chatInput" });
    await flushMicrotasks(1);
    const taskHintHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taskHintHtml.includes('id="ta-cmd-hint"') &&
      taskHintHtml.includes('data-cmd-hint="task"') &&
      taskHintHtml.includes('data-a="ta-cmd-hint-close"'),
      "expected typing @задание to render dismissible usage hint card with close button"
    );
    clickAction(envTeacherAgent, { a: "ta-cmd-hint-close" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-cmd-hint"'),
      "expected clicking × on @задание hint card to dismiss it"
    );
    globalThis.EGE.views.teacherAgent.onInput("Подготовь практику\nпо JOIN для ИС-21", "ta-chat-input", { taInput: "chatInput" });
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
    await flushMicrotasks(2);
    const taTaskAskHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      globalThis.EGE.views.teacherAgent._state.chatMessages.slice(-1)[0].triggeredCommand === "@задание" &&
      taTaskAskHtml.includes("ta-proposal-card") &&
      taTaskAskHtml.includes('data-a="ta-prop-action"') &&
      taTaskAskHtml.includes("Создать новый курс") &&
      taTaskAskHtml.includes("Дополнить существующий") &&
      taTaskAskHtml.includes('data-a="ta-prop-module"') &&
      !taTaskAskHtml.slice(taTaskAskHtml.lastIndexOf('data-prop-kind="assignment"')).includes("Только в «Материалы»"),
      "expected multiline assignment fallback to render proposal with new course vs supplement existing own course, module & topic choices, and no materials_only"
    );
    const lastMsgIdx = String(globalThis.EGE.views.teacherAgent._state.chatMessages.length - 1);
    clickAction(envTeacherAgent, { a: "ta-prop-apply", msgIdx: lastMsgIdx });
    await flushMicrotasks(2);
    const taTaskDoneHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taTaskDoneHtml.includes("ta-prop-done") &&
      taTaskDoneHtml.includes("Открыть в «Курсах»"),
      "expected applying assignment proposal to render confirmation with Открыть в «Курсах»"
    );
    // Live HTTP mode: plain natural messages MUST route directly to backend chat-sessions (MCP tool selection)
    {
      const calledUrls = [];
      const prevFetch = globalThis.fetch;
      const stSnap = globalThis.EGE.views.teacherAgent._state;
      const savedData = JSON.parse(JSON.stringify(stSnap.data));
      const savedMsgs = stSnap.chatMessages.slice();
      const savedActiveChat = stSnap.activeChatSessionId;
      globalThis.fetch = async (url, opts) => {
        const u = String(url || "");
        calledUrls.push(u);
        const mkResp = (obj) => ({ ok: true, status: 200, text: async () => JSON.stringify(obj), json: async () => obj });
        if (u.includes("/messages") && opts && opts.method === "POST") {
          const bodyObj = JSON.parse(String(opts.body || "{}"));
          const msgText = bodyObj.message || "";
          return mkResp({
            ok: true,
            session: { id: "mcp-live-1", title: "MCP Live" },
            messages: [
              { id: "m1", role: "user", content: msgText, meta: {} },
              {
                id: "m2",
                role: "assistant",
                content: "Нашёл требования в документах кафедры и подготовил предложение.",
                modelLabel: "GigaChat 3 (MCP)",
                meta: {
                  toolsCalled: ["search_course"],
                  toolRouter: "llm_mcp",
                  triggeredCommand: "@поиск",
                  triggeredAuto: true,
                  searchCard: {
                    query: msgText,
                    engine: "lancedb",
                    searchScopeLabel: "Свои курсы и кафедра",
                    requirements: [{ docTitle: "Методичка по SQL", section: "Раздел 4.2 JOIN", excerpt: "Сдать .sql файл.", deliverableFormat: ".sql" }],
                    results: [{ title: "Практика JOIN", courseTitle: "Базы данных", docTitle: "Методичка по SQL", section: "Раздел 4.2 JOIN", score: 0.96, snippet: "INNER и LEFT JOIN" }]
                  },
                  courseProposal: {
                    id: "mcp-prop-1",
                    kind: "search_enrichment",
                    title: "Дополнить курс по найденным требованиям",
                    allowCreateNewCourse: false,
                    allowMaterialsOnly: true,
                    recommendedCourseId: "c1",
                    courses: [{ courseId: "c1", title: "Базы данных", score: 12, modules: [{ moduleId: "m1", title: "Модуль JOIN", topics: [{ topicId: "t1", title: "SQL JOIN" }] }] }],
                    proposedStepTitle: "Практикум по JOIN",
                    proposedContentMd: "Выполните INNER и LEFT JOIN."
                  }
                }
              }
            ]
          });
        }
        if (u.includes("/publish-assignment/apply") && opts && opts.method === "POST") {
          const b = JSON.parse(String(opts.body || "{}"));
          return mkResp({
            ok: true,
            courseId: b.courseId || "db",
            moduleId: b.moduleId || "db-m1",
            topicId: b.topicId || "db-t-agg",
            groupName: b.groupName || "ИС-21",
            summary: `Задание «Группировка GROUP BY и HAVING» открыто для ${b.groupName || "ИС-21"}.`
          });
        }
        if (u.includes("/state")) return mkResp({ ok: true, model: "GigaChat-Max", configured: true, chatSessions: [{ id: "mcp-live-1", title: "MCP Live" }], workSessions: [] });
        return mkResp({ ok: true });
      };
      try {
        globalThis.EGE.views.teacherAgent.onInput("Что требуется для практики по JOIN у ИС-21?", "ta-chat-input", { taInput: "chatInput" });
        envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
        await flushMicrotasks(12);
        assert(
          calledUrls.some((u) => u.includes("/api/teacher-agent/chat-sessions/") && u.endsWith("/messages")),
          "expected live-mode plain natural query to POST directly to /api/teacher-agent/chat-sessions/.../messages"
        );
        assert(
          !calledUrls.some((u) => u.includes("/rag-search") || u.includes("/task-proposal")),
          "expected live-mode plain natural query NOT to hijack into /rag-search or /task-proposal"
        );
        const mcpLiveHtml = envTeacherAgent.elements.get("main").innerHTML;
        const mcpLastUiMsg = stSnap.chatMessages.slice(-1)[0];
        const mcpLastBubble = mcpLiveHtml.slice(mcpLiveHtml.lastIndexOf('class="ta-msg is-assistant"'));
        assert(
          Array.isArray(mcpLastUiMsg.toolsCalled) &&
          mcpLastUiMsg.toolsCalled.includes("search_course") &&
          !mcpLastBubble.includes("search_course") &&
          !mcpLastBubble.includes("@поиск") &&
          mcpLiveHtml.includes("Методичка по SQL") &&
          mcpLiveHtml.includes("Раздел 4.2 JOIN") &&
          mcpLiveHtml.includes("ta-proposal-card"),
          "expected MCP tool metadata to remain stored in state while rich cards render without leaking tool/command pills"
        );
        // Hydrate persisted appliedPractice into courseProposal.uiState.appliedResult & render PPTX button with slide count
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(1);
        const appliedPayload = await globalThis.fetch("/api/teacher-agent/chat-sessions/mcp-live-1/messages", {
          method: "POST",
          body: JSON.stringify({ message: "dummy" })
        }).then((r) => r.json());
        assert(appliedPayload && appliedPayload.ok, "mock fetch ok");
        stSnap.chatMessages = [
          {
            id: "mem-u1",
            role: "user",
            content: "Сделай практику для моих студентов",
            meta: {}
          },
          {
            id: "mem-a1",
            role: "assistant",
            content: "Подготовил практику.",
            meta: {
              courseProposal: {
                kind: "assignment",
                title: "Куда поместить?",
                courses: [{ courseId: "db", title: "Базы данных", modules: [] }]
              },
              appliedPractice: {
                ok: true,
                courseId: "db",
                topicId: "db-t-new",
                tab: "program",
                summary: "Добавлена новая тема «Практика: Оконные функции»."
              }
            }
          },
          {
            id: "mem-a2",
            role: "assistant",
            content: "Готова презентация PPTX.",
            meta: {
              presentation: {
                presentationId: "pptx-1",
                filename: "okonnye-funkcii_pptx-1.pptx",
                downloadUrl: "/api/teacher-agent/presentations/pptx-1/download",
                slideCount: 6
              }
            }
          }
        ].map((item) => {
          const cloned = Object.assign({}, item, {
            courseProposal: item.meta.courseProposal ? Object.assign({}, item.meta.courseProposal, {
              uiState: item.meta.appliedPractice ? { appliedResult: item.meta.appliedPractice, expanded: true } : undefined
            }) : null,
            presentation: item.meta.presentation || null
          });
          return cloned;
        });
        stSnap.messages = stSnap.chatMessages;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(1);
        const memHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          memHtml.includes("ta-prop-done") &&
          memHtml.includes("Практика: Оконные функции") &&
          memHtml.includes("Скачать okonnye-funkcii_pptx-1.pptx (6 сл.)"),
          "expected appliedPractice memory confirmation and PPTX download button with slide count"
        );

        // Publish-assignment card: memory_found -> select_hidden -> not found -> create new assignment for ИС-21 + persisted published state
        stSnap.chatMessages = [
          {
            id: "pub-u1",
            role: "user",
            content: "Опубликуй это задание для ИС-21",
            meta: {}
          },
          {
            id: "pub-a1",
            role: "assistant",
            content: "Нашёл в памяти чата задание.",
            meta: {
              publishProposal: {
                kind: "publish_assignment",
                mode: "memory_found",
                groupName: "ИС-21",
                title: "Публикация задания для ИС-21",
                subtitle: "Из памяти этого чата",
                recommendedCourseId: "db",
                totalHiddenCount: 1,
                memoryTarget: {
                  courseId: "db",
                  courseTitle: "Базы данных",
                  moduleId: "db-m1",
                  moduleNumber: 1,
                  moduleTitle: "Основы SQL и объединения",
                  topicId: "db-t-agg",
                  topicTitle: "Группировка GROUP BY и HAVING",
                  effectiveHidden: true,
                  moduleHidden: false
                },
                courses: [
                  {
                    courseId: "db",
                    title: "Базы данных",
                    subject: "Информатика и БД",
                    groups: ["ИС-21"],
                    hiddenCount: 1,
                    groupMatched: true,
                    recommendedModuleId: "db-m1",
                    recommendedTopicId: "db-t-agg",
                    modules: [
                      {
                        id: "db-m1",
                        number: 1,
                        title: "Основы SQL и объединения",
                        hidden: false,
                        hiddenCount: 1,
                        totalTopics: 2,
                        hiddenTopics: [
                          { id: "db-t-agg", number: 2, title: "Группировка GROUP BY и HAVING", effectiveHidden: true }
                        ]
                      }
                    ]
                  }
                ]
              }
            }
          }
        ].map((item) => globalThis.EGE._ta.mapServerMsgToUi(item));
        stSnap.messages = stSnap.chatMessages;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(1);
        const pubMemHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          pubMemHtml.includes("Память чата") &&
          pubMemHtml.includes("Раскрыть и опубликовать для ИС-21") &&
          pubMemHtml.includes('data-a="ta-pub-switch-select"'),
          "expected publishProposal memory_found card with 1-click reveal and switch-to-select button"
        );
        clickAction(envTeacherAgent, { a: "ta-pub-switch-select", msgIdx: "1" });
        await flushMicrotasks(1);
        const pubSelHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          pubSelHtml.includes("Выберите ваш курс") &&
          pubSelHtml.includes("Скрыто тем: 1") &&
          pubSelHtml.includes("Группировка GROUP BY и HAVING") &&
          pubSelHtml.includes('data-a="ta-pub-not-found"'),
          "expected select_hidden view to list own course, module, and hidden topic chips"
        );
        clickAction(envTeacherAgent, { a: "ta-pub-not-found", msgIdx: "1" });
        await flushMicrotasks(1);
        const pubNotFoundHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          pubNotFoundHtml.includes("Нужное задание не найдено среди скрытых") &&
          pubNotFoundHtml.includes("Создать новое задание для ИС-21?") &&
          pubNotFoundHtml.includes('data-a="ta-pub-create-new"'),
          "expected clicking Нет нужного в скрытых to offer creating a new assignment for ИС-21"
        );
        clickAction(envTeacherAgent, { a: "ta-pub-back-hidden", msgIdx: "1" });
        await flushMicrotasks(1);
        clickAction(envTeacherAgent, { a: "ta-pub-apply", msgIdx: "1" });
        await flushMicrotasks(12);
        const pubDoneHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          pubDoneHtml.includes("ta-prop-done") &&
          pubDoneHtml.includes("для ИС-21") &&
          pubDoneHtml.includes('data-a="ta-rag-open-course"'),
          "expected ta-pub-apply to show green published confirmation with open-course button"
        );
      } finally {
        if (typeof prevFetch === "undefined") delete globalThis.fetch;
        else globalThis.fetch = prevFetch;
        stSnap.data = savedData;
        stSnap.chatMessages = savedMsgs;
        stSnap.messages = savedMsgs;
        stSnap.activeChatSessionId = savedActiveChat;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
      }
    }
    globalThis.EGE.views.teacherAgent.onFilesChange([{ name: "screen.png", type: "image/png" }]);
    await flushMicrotasks(1);
    const taPhotoHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taPhotoHtml.includes("ta-ag-files-row") &&
      taPhotoHtml.includes("ta-ag-thumb-item"),
      "expected photo upload to render thumbnail strip above composer textarea"
    );
    clickAction(envTeacherAgent, { a: "ta-clear-file", idx: "0" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes("ta-ag-thumb-item"),
      "expected removing attached photo to clear thumbnail strip"
    );
    globalThis.EGE.views.teacherAgent.onFilesChange([
      { name: "screen.png", type: "image/png" },
      { name: "doc-d0000000000001.docx", type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" },
      { name: "КПУР КИР.xlsx", type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" },
      { name: "Лекция_JOIN.pptx", type: "application/vnd.openxmlformats-officedocument.presentationml.presentation" }
    ]);
    await flushMicrotasks(1);
    const mixedFilesHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      mixedFilesHtml.includes("ta-ag-thumb-item") &&
      mixedFilesHtml.includes("ta-ag-file-card") &&
      mixedFilesHtml.includes("DOCX") &&
      mixedFilesHtml.includes("XLSX") &&
      mixedFilesHtml.includes("PPTX") &&
      mixedFilesHtml.includes("doc-d0000000000001") &&
      mixedFilesHtml.includes("КПУР КИР") &&
      mixedFilesHtml.includes("Лекция_JOIN"),
      "expected mixed photo + DOCX/XLSX/PPTX files to render uniform composer cards"
    );
    for (let i = 0; i < 4; i++) {
      clickAction(envTeacherAgent, { a: "ta-clear-file", idx: "0" });
      await flushMicrotasks(1);
    }
    {
      const prevFetch = globalThis.fetch;
      const stSnap = globalThis.EGE.views.teacherAgent._state;
      const savedData = JSON.parse(JSON.stringify(stSnap.data));
      const savedMsgs = stSnap.chatMessages.slice();
      const savedActiveChat = stSnap.activeChatSessionId;
      const postedPayloads = [];
      const tinyPng = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==";
      const mockMsgs = [
        {
          id: "vu-1",
          role: "user",
          content: "Что в этом файле есть?",
          meta: {
            attachments: [{ name: "photo.png", kind: "image", dataUrl: tinyPng }]
          }
        },
        {
          id: "va-1",
          role: "assistant",
          content: "На фото красный квадрат.",
          modelLabel: "Claude Opus 5.5 · XHigh",
          meta: {}
        }
      ];
      globalThis.fetch = async (url, init) => {
        const u = String(url || "");
        const mkResp = (obj) => ({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          text: async () => JSON.stringify(obj),
          json: async () => obj
        });
        if (u.includes("/chat-sessions/") && u.includes("/messages")) {
          const parsedBody = JSON.parse(String((init && init.body) || "{}"));
          postedPayloads.push(parsedBody);
          return mkResp({
            ok: true,
            reply: "На фото красный квадрат.",
            session: { id: "vision-chat-1", title: "Фото", model: "claude-opus-5-5" },
            messages: mockMsgs
          });
        }
        if (u.includes("/state")) {
          return mkResp({
            ok: true,
            model: "claude-opus-5-5",
            configured: true,
            chatSessions: [{ id: "vision-chat-1", title: "Фото", model: "claude-opus-5-5" }],
            activeChatSessionId: "vision-chat-1",
            activeChatMessages: mockMsgs,
            workSessions: []
          });
        }
        return mkResp({ ok: true });
      };
      try {
        stSnap.chatMessages = [];
        stSnap.messages = stSnap.chatMessages;
        stSnap.activeChatSessionId = "vision-chat-1";
        stSnap.pendingFiles.push({
          id: "att-vis-1",
          name: "photo.png",
          kind: "image",
          mimeType: "image/png",
          dataUrl: tinyPng,
          text: ""
        });
        globalThis.EGE.views.teacherAgent.onInput("Что в этом файле есть?", "ta-chat-input", { taInput: "chatInput" });
        envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
        await flushMicrotasks(12);
        assert(
          postedPayloads.length === 1 &&
          Array.isArray(postedPayloads[0].attachmentImages) &&
          postedPayloads[0].attachmentImages.length === 1 &&
          postedPayloads[0].attachmentImages[0].dataUrl === tinyPng &&
          !String(postedPayloads[0].message || "").includes("[Прикреплены фото:"),
          "expected sendChat to include attachmentImages dataUrl in request JSON without [Прикреплены фото:] text"
        );
        const visHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          visHtml.includes('class="ta-msg-thumb"') &&
          visHtml.includes(tinyPng) &&
          visHtml.includes("На фото красный квадрат."),
          "expected user bubble to keep image thumbnail after server response arrives"
        );
      } finally {
        if (typeof prevFetch === "undefined") delete globalThis.fetch;
        else globalThis.fetch = prevFetch;
        stSnap.data = savedData;
        stSnap.chatMessages = savedMsgs;
        stSnap.messages = savedMsgs;
        stSnap.activeChatSessionId = savedActiveChat;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(1);
      }
    }
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    await flushMicrotasks(1);
    const taModelPopHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taModelPopHtml.includes('id="ta-model-popover"') &&
      taModelPopHtml.includes('class="ta-model-popover is-pop-enter"') &&
      taModelPopHtml.includes('id="ta-model-list-view"') &&
      taModelPopHtml.indexOf('id="ta-chat-input"') < taModelPopHtml.indexOf('class="ta-ag-bar"') &&
      taModelPopHtml.indexOf('class="ta-ag-bar"') < taModelPopHtml.indexOf('id="ta-model-popover"') &&
      taModelPopHtml.includes("GigaChat 3") &&
      taModelPopHtml.includes("Gemini 4 Neon") &&
      taModelPopHtml.includes("Orchestrator") &&
      taModelPopHtml.includes("Квота") &&
      !taModelPopHtml.includes('id="ta-thinking-popover"') &&
      !taModelPopHtml.includes("ta-effort-flyout") &&
      !taModelPopHtml.includes("Extra High") &&
      taModelPopHtml.indexOf("GigaChat 3") < taModelPopHtml.indexOf("Gemini 4 Neon"),
      "expected single-card model popover anchored inside .ta-ag-bar with is-pop-enter, GigaChat 3 first, Gemini 4 Neon, Orchestrator, Квота, and NO Усилие for GigaChat 3"
    );
    clickAction(envTeacherAgent, { a: "ta-usage-toggle" });
    await flushMicrotasks(1);
    const taUsagePopHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taUsagePopHtml.includes('id="ta-usage-popover"') &&
      !taUsagePopHtml.includes("ta-model-popover is-pop-enter") &&
      taUsagePopHtml.includes('data-a="ta-model-back"') &&
      taUsagePopHtml.includes("Недельный лимит") &&
      taUsagePopHtml.includes("Лимит 5ч") &&
      taUsagePopHtml.includes("Контекстное окно") &&
      taUsagePopHtml.includes(" из ") &&
      taUsagePopHtml.includes('data-a="ta-dsh-compact"') &&
      taUsagePopHtml.includes('data-a="ta-check-usage"') &&
      taUsagePopHtml.indexOf('data-a="ta-dsh-compact"') < taUsagePopHtml.indexOf('data-a="ta-check-usage"') &&
      !taUsagePopHtml.includes("Использовано") &&
      !taUsagePopHtml.includes("Без лимита по времени") &&
      !taUsagePopHtml.includes('id="ta-model-list-view"'),
      "expected minimal sliding Usage view inside popover with back button, Сжать left of Обновить, and 3 percentage limits"
    );
    clickAction(envTeacherAgent, { a: "ta-model-back" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-model-list-view"') &&
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-usage-popover"'),
      "expected back button to return to model list"
    );
    assert(
      taModelPopHtml.includes('class="ta-model-opt-row"') &&
      taModelPopHtml.includes('data-a="ta-model-effort-open" data-model="gemini4-neon"') &&
      !taModelPopHtml.includes('data-a="ta-model-effort-open" data-model="gigachat3"') &&
      !taModelPopHtml.includes("Усилие"),
      "expected split model row with independent reasoning trigger only on thinking models and zero Усилие"
    );
    clickAction(envTeacherAgent, { a: "ta-model-pick", model: "gemini4-neon" });
    await flushMicrotasks(1);
    const taDirectPickHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !taDirectPickHtml.includes('id="ta-model-popover"') &&
      taDirectPickHtml.includes("Gemini 4 Neon"),
      "expected clicking left part of split row to pick Gemini 4 Neon immediately and close popover"
    );
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-model-effort-open", model: "gemini4-neon" });
    await flushMicrotasks(1);
    const taGeminiPopHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taGeminiPopHtml.includes('id="ta-model-list-view"') &&
      taGeminiPopHtml.includes('id="ta-thinking-popover"') &&
      taGeminiPopHtml.includes("ta-effort-flyout") &&
      !taGeminiPopHtml.includes("ta-effort-flyout-head") &&
      !taGeminiPopHtml.includes("Рассуждение") &&
      taGeminiPopHtml.includes("Extra High") &&
      !taGeminiPopHtml.includes("Усилие") &&
      !taGeminiPopHtml.includes("Thinking effort"),
      "expected clicking chevron trigger to open clean headerless level flyout alongside model list"
    );
    clickAction(envTeacherAgent, { a: "ta-thinking-pick", model: "gemini4-neon", level: "High" });
    await flushMicrotasks(1);
    const taPickedHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !taPickedHtml.includes('id="ta-model-popover"') &&
      taPickedHtml.includes("Gemini 4 Neon") &&
      taPickedHtml.includes("High"),
      "expected picking reasoning level to update active model to Gemini 4 Neon · High and close popover"
    );
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    clickAction(envTeacherAgent, { a: "ta-model-pick", model: "gigachat3" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    clickAction(envTeacherAgent, { a: "ta-model-effort-open", model: "orchestrator" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-thinking-pick", model: "orchestrator", level: "Extra High" });
    await flushMicrotasks(1);
    const taCrossPickHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !taCrossPickHtml.includes('id="ta-model-popover"') &&
      taCrossPickHtml.includes("Orchestrator") &&
      taCrossPickHtml.includes("Extra High"),
      "expected picking reasoning level on another model in flyout to switch both active model and effort"
    );
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    clickAction(envTeacherAgent, { a: "ta-model-pick", model: "gigachat3" });
    await flushMicrotasks(1);
    const taBackToGigaHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !taBackToGigaHtml.includes('id="ta-model-popover"') &&
      !taBackToGigaHtml.includes('data-a="ta-msg-speak"') &&
      taBackToGigaHtml.includes("GigaChat 3"),
      "expected switching back to GigaChat 3 to close popover immediately without Speak button"
    );
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-model-popover"'),
      "expected ta-model-menu-toggle to reopen model popover"
    );
    EGE.views.teacherAgent.onInput("Привет", "ta-chat-input", { taInput: "chatInput" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-model-popover"'),
      "expected typing into #ta-chat-input to close open model popover immediately"
    );
    clickAction(envTeacherAgent, { a: "ta-model-menu-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-model-popover"'),
      "expected model popover open before outside click"
    );
    envTeacherAgent.emitDoc("click", {
      target: { closest: () => null, dataset: {} },
      preventDefault() {}
    });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-model-popover"'),
      "expected clicking empty space outside popover to close #ta-model-popover"
    );
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    const taWorkHtml = envTeacherAgent.elements.get("main").innerHTML;
    const taWorkSideHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      taWorkHtml.includes('class="ta-workspace-body is-unified-side"') &&
      !taWorkHtml.includes('id="ta-entity-rail"') &&
      taWorkHtml.includes('id="ta-mode-seg"') &&
      taWorkHtml.indexOf('class="ta-session-bar-right"') < taWorkHtml.indexOf('id="ta-mode-seg"') &&
      taWorkHtml.includes('data-a="ta-perm-menu-toggle"') &&
      taWorkHtml.includes('data-a="ta-voice-toggle"') &&
      taWorkHtml.includes('title="Голосовой ввод (GigaASR)"') &&
      taWorkHtml.includes("Turbo") &&
      taWorkHtml.includes('id="ta-chat-input"') &&
      !taWorkHtml.includes('id="ta-session-trigger"') &&
      !taWorkHtml.includes("ta-session-new-btn") &&
      taWorkSideHtml.includes('id="ta-new-work-btn"') &&
      taWorkSideHtml.includes("Новый чат") &&
      taWorkSideHtml.indexOf('id="ta-new-work-btn"') < taWorkSideHtml.indexOf("Проекты") &&
      taWorkHtml.includes('id="ta-composer-ctx-bar"') &&
      taWorkHtml.includes('id="ta-ctx-env-btn"') &&
      taWorkHtml.includes('id="ta-ctx-proj-btn"') &&
      !taWorkHtml.includes('class="ta-session-badge"') &&
      !taWorkHtml.includes(">Агент<") &&
      taWorkHtml.includes('class="ta-welcome-logo"') &&
      taWorkHtml.includes("С возвращением, Анна. Что сделаем сегодня?") &&
      !taWorkHtml.includes("Черновики и PPTX") &&
      !taWorkHtml.includes("ta-work-tools-bar"),
      "expected Работа mode to place mode switcher top-right in .ta-session-bar-right, render + Новый чат above Проекты in #side-ta-slot, remove session dropdown trigger, and keep Turbo button"
    );
    assert(
      globalThis.EGE.views.teacherAgent._state.chatMessages.length >= 2 &&
      globalThis.EGE.views.teacherAgent._state.workMessages.length === 0,
      "expected Чат and Работа to have separate message arrays"
    );
    // Проверка скрытия мс / токенов / кэша и потокового пузыря #ta-stream-msg
    {
      const taStCheck = globalThis.EGE.views.teacherAgent._state;
      taStCheck.chatMessages.push({
        role: "assistant",
        content: "Ответ без технической строки.",
        modelLabel: "Claude Fable 5.2",
        dshWorker: {
          agentMode: "chat",
          durationMs: 9883,
          workspaceFiles: [],
          usage: { totalTokens: 4067, cacheHitPct: 84.9 }
        }
      });
      taStCheck.streamMsg = {
        mode: "chat",
        sessionId: "new",
        modelLabel: "Claude Fable 5.2",
        statusLabel: "Думаю…",
        content: ""
      };
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
      await flushMicrotasks(1);
      const htmlStreamInit = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        !htmlStreamInit.includes("9883 мс") &&
        !htmlStreamInit.includes("4067 ток.") &&
        !htmlStreamInit.includes("кэш 84.9%") &&
        htmlStreamInit.includes('id="ta-stream-msg"') &&
        htmlStreamInit.includes('id="ta-stream-msg-body"') &&
        htmlStreamInit.includes("Думаю…"),
        "expected no ms/tokens/cache footer and initial streaming status bubble"
      );
      taStCheck.streamMsg.content = "Первое второе третье";
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
      await flushMicrotasks(1);
      const htmlStreamWords = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        htmlStreamWords.includes("Первое второе третье") &&
        htmlStreamWords.includes("ta-stream-caret"),
        "expected streamed words and blinking caret inside #ta-stream-msg-body"
      );
      taStCheck.streamMsg = null;
      taStCheck.chatMessages.pop();
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(1);
    }
    // Simplified voice UI & gray interim dictation check
    {
      const prevSR = globalThis.SpeechRecognition;
      let mockRec = null;
      globalThis.SpeechRecognition = function () {
        mockRec = this;
        this.start = () => {};
        this.abort = () => {};
        this.stop = () => {};
      };
      try {
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(1);
        clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
        await flushMicrotasks(1);
        const recHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          !recHtml.includes("ta-voice-strip") &&
          !recHtml.includes("Озвучка ответов") &&
          !recHtml.includes("Готово") &&
          !recHtml.includes("Отмена") &&
          recHtml.includes('placeholder="Говорите…"') &&
          recHtml.includes("ta-ag-icon-btn is-listening") &&
          recHtml.includes("ta-mic-eq") &&
          recHtml.includes("Остановить запись") &&
          recHtml.includes("ta-ag-send-btn is-voice-send") &&
          recHtml.includes("Остановить и отправить"),
          "expected active mic UI to show red equalizer button, Stop Recording / Stop Recording and Send tooltips, placeholder Говорите…, and NO legacy strip buttons"
        );
        if (mockRec && typeof mockRec.onresult === "function") {
          mockRec.onresult({
            results: [{ isFinal: false, 0: { transcript: "Привет. Тест диктовки" } }]
          });
          await flushMicrotasks(1);
          const interimHtml = envTeacherAgent.elements.get("main").innerHTML;
          assert(
            interimHtml.includes("ta-input-stage has-interim") &&
            interimHtml.includes('placeholder=""') &&
            !interimHtml.includes('placeholder="Говорите…"') &&
            interimHtml.includes('class="ta-voice-interim">Привет. Тест диктовки</span>'),
            "expected live speech recognition interim transcript to render inline in muted gray with cleared placeholder"
          );
          // Enter while listening stops recording and sends immediately
          globalThis.EGE.views.teacherAgent.onKeyDown({ key: "Enter", shiftKey: false, preventDefault() {} });
          await flushMicrotasks(2);
          const sentHtml = envTeacherAgent.elements.get("main").innerHTML;
          assert(
            !globalThis.EGE.views.teacherAgent._state.listening &&
            !globalThis.EGE.views.teacherAgent._state.voiceInterim &&
            sentHtml.includes("Привет. Тест диктовки"),
            "expected pressing Enter during voice dictation to commit interim text and send message"
          );
        }
        // Instant synchronous stop via ta-voice-toggle (SpeechRecognition live text + zero /audio/transcriptions fetch)
        {
          const stVoice = globalThis.EGE.views.teacherAgent._state;
          const prevFetch = globalThis.fetch;
          const prevNav = globalThis.navigator;
          const prevMR = globalThis.MediaRecorder;
          let asrFetchCalls = 0;
          globalThis.fetch = async (url, opts) => {
            if (String(url || "").includes("/audio/transcriptions")) asrFetchCalls += 1;
            return prevFetch ? prevFetch(url, opts) : { ok: true, status: 200, text: async () => "{}", json: async () => ({}) };
          };
          globalThis.MediaRecorder = function () {
            this.state = "recording";
            this.start = () => {};
            this.stop = () => { this.state = "inactive"; if (this.onstop) this.onstop(); };
          };
          globalThis.navigator = {
            mediaDevices: {
              getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] })
            }
          };
          try {
            stVoice.chatInput = "";
            stVoice.chatDraftInput = "";
            clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
            assert(stVoice.listening === true, "expected SpeechRecognition to start synchronously (0ms)");
            if (mockRec && typeof mockRec.onresult === "function") {
              mockRec.onresult({ results: [{ isFinal: false, 0: { transcript: "Быстрый стоп" } }] });
            }
            clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
            assert(
              stVoice.listening === false &&
              stVoice.voiceBusy === false &&
              stVoice.chatInput === "Быстрый стоп" &&
              asrFetchCalls === 0,
              "expected clicking ta-voice-toggle to stop synchronously, commit interim text, and make 0 ASR requests"
            );

            // MediaRecorder-only mode without speech stops immediately with 0 ASR requests
            delete globalThis.SpeechRecognition;
            clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
            assert(stVoice.listening === true, "expected MediaRecorder fallback to enter listening state immediately");
            await flushMicrotasks(2);
            clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
            assert(
              stVoice.listening === false &&
              stVoice.voiceBusy === false &&
              asrFetchCalls === 0,
              "expected silent MediaRecorder stop to reset immediately with 0 ASR requests"
            );

            // Clicking ta-voice-toggle while voiceBusy === true cancels busy state immediately
            stVoice.voiceBusy = true;
            clickAction(envTeacherAgent, { a: "ta-voice-toggle" });
            assert(
              stVoice.voiceBusy === false &&
              stVoice.listening === false,
              "expected clicking ta-voice-toggle while voiceBusy to cancel immediately"
            );
          } finally {
            globalThis.fetch = prevFetch;
            globalThis.navigator = prevNav;
            if (typeof prevMR === "undefined") delete globalThis.MediaRecorder;
            else globalThis.MediaRecorder = prevMR;
          }
        }
      } finally {
        globalThis.EGE.views.teacherAgent._state.listening = false;
        globalThis.EGE.views.teacherAgent._state.voiceInterim = "";
        globalThis.EGE.views.teacherAgent._state.chatInput = "";
        globalThis.EGE.views.teacherAgent._state.chatDraftInput = "";
        if (typeof prevSR === "undefined") delete globalThis.SpeechRecognition;
        else globalThis.SpeechRecognition = prevSR;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
        await flushMicrotasks(1);
      }
    }
    // User message hover bar: Copy & Undo to this point
    {
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
      await flushMicrotasks(1);
      const stChat = globalThis.EGE.views.teacherAgent._state;
      const beforeCount = stChat.chatMessages.length;
      const lastUserIdx = stChat.chatMessages.map((m) => m.role).lastIndexOf("user");
      assert(lastUserIdx >= 0, "expected at least one user message before user hover bar check");
      const lastUserText = stChat.chatMessages[lastUserIdx].content;
      const uBarHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        uBarHtml.includes("ta-user-turn") &&
        uBarHtml.includes("ta-user-msg-bar") &&
        uBarHtml.includes('data-a="ta-user-copy"') &&
        uBarHtml.includes('data-a="ta-user-undo"') &&
        uBarHtml.includes("Откатить до этого момента"),
        "expected user message bubbles to render hover action bar with Copy and Undo to this point"
      );
      clickAction(envTeacherAgent, { a: "ta-user-copy", msgIdx: String(lastUserIdx) });
      await flushMicrotasks(1);
      assert(
        Boolean(stChat.copiedMsgKey) &&
        envTeacherAgent.elements.get("main").innerHTML.includes("ta-user-act-btn is-copied"),
        "expected clicking user copy action to mark button as copied"
      );
      clickAction(envTeacherAgent, { a: "ta-user-undo", msgIdx: String(lastUserIdx) });
      await flushMicrotasks(1);
      assert(
        stChat.chatMessages.length === lastUserIdx &&
        stChat.chatMessages.length < beforeCount &&
        stChat.chatInput === lastUserText,
        "expected clicking Undo to this point to truncate messages from target user turn and restore its text into composer"
      );
      stChat.copiedMsgKey = "";
      stChat.chatInput = "";
      stChat.chatDraftInput = "";
      // Assistant message Copy & Download + clean schedule formatting
      {
        const taApi = globalThis.EGE.views.teacherAgent;
        const todayCard = {
          periodLabel: "Сегодня",
          uniCount: 2,
          tutorCount: 0,
          weeks: [
            {
              key: "mcp-today",
              label: "Сегодня",
              rangeLabel: "",
              uniCount: 2,
              tutorCount: 0,
              days: [
                {
                  label: "ср, 2 дек.",
                  items: [
                    { time: "09:00–10:30", title: "Базы данных (SQL JOIN)", meta: "КФЕН · А-305", tag: "Пара · З-Б-ИВТ-23" },
                    { time: "11:00–12:30", title: "Анализ данных (SQL JOIN)", meta: "КФЕН · Б-204", tag: "Пара · Б-ПИ-22" }
                  ]
                }
              ]
            }
          ]
        };
        const twoWeekCard = {
          periodLabel: "Эта и следующая неделя",
          uniCount: 6,
          tutorCount: 0,
          weeks: [
            {
              key: "mcp-w0",
              label: "Эта неделя",
              rangeLabel: "30 нояб. – 6 дек.",
              uniCount: 3,
              tutorCount: 0,
              days: [
                {
                  label: "ср, 2 дек.",
                  items: [
                    { time: "09:00–10:30", title: "Базы данных (SQL JOIN)", meta: "КФЕН · А-305", tag: "Пара · З-Б-ИВТ-23" },
                    { time: "11:00–12:30", title: "Анализ данных (SQL JOIN)", meta: "КФЕН · Б-204", tag: "Пара · Б-ПИ-22" }
                  ]
                },
                {
                  label: "пт, 4 дек.",
                  items: [
                    { time: "14:00–15:30", title: "Базы данных (Агрегация)", meta: "КФЕН · А-305", tag: "Пара · З-Б-ИВТ-23" }
                  ]
                }
              ]
            },
            {
              key: "mcp-w1",
              label: "Следующая неделя",
              rangeLabel: "7–13 дек.",
              uniCount: 3,
              tutorCount: 0,
              days: [
                {
                  label: "ср, 9 дек.",
                  items: [
                    { time: "09:00–10:30", title: "Базы данных (SQL JOIN)", meta: "КФЕН · А-305", tag: "Пара · З-Б-ИВТ-23" },
                    { time: "11:00–12:30", title: "Анализ данных (SQL JOIN)", meta: "КФЕН · Б-204", tag: "Пара · Б-ПИ-22" }
                  ]
                },
                {
                  label: "пт, 11 дек.",
                  items: [
                    { time: "14:00–15:30", title: "Базы данных (Агрегация)", meta: "КФЕН · А-305", tag: "Пара · З-Б-ИВТ-23" }
                  ]
                }
              ]
            }
          ]
        };
        const expectedToday = [
          "ср, 2 дек.",
          "09:00–10:30 Базы данных (SQL JOIN) · КФЕН · А-305 Пара · З-Б-ИВТ-23",
          "11:00–12:30 Анализ данных (SQL JOIN) · КФЕН · Б-204 Пара · Б-ПИ-22"
        ].join("\n");
        const expectedTwoWeeks = [
          "Эта неделя",
          "ср, 2 дек.",
          "09:00–10:30 Базы данных (SQL JOIN) · КФЕН · А-305 Пара · З-Б-ИВТ-23",
          "11:00–12:30 Анализ данных (SQL JOIN) · КФЕН · Б-204 Пара · Б-ПИ-22",
          "пт, 4 дек.",
          "14:00–15:30 Базы данных (Агрегация) · КФЕН · А-305 Пара · З-Б-ИВТ-23",
          "",
          "Следующая неделя",
          "ср, 9 дек.",
          "09:00–10:30 Базы данных (SQL JOIN) · КФЕН · А-305 Пара · З-Б-ИВТ-23",
          "11:00–12:30 Анализ данных (SQL JOIN) · КФЕН · Б-204 Пара · Б-ПИ-22",
          "пт, 11 дек.",
          "14:00–15:30 Базы данных (Агрегация) · КФЕН · А-305 Пара · З-Б-ИВТ-23"
        ].join("\n");
        assert(
          taApi.formatAssistantMsgExportText({ role: "assistant", content: "Шум от LLM", scheduleCard: todayCard }) === expectedToday,
          "expected clean single-day schedule copy format without Сегодня or counters"
        );
        assert(
          taApi.formatAssistantMsgExportText({ role: "assistant", content: "Шум от LLM", scheduleCard: twoWeekCard }) === expectedTwoWeeks,
          "expected clean two-week schedule copy format matching reference"
        );
        assert(
          taApi.formatAssistantMsgExportText({ role: "assistant", content: "  Готовый ответ ИИ  " }) === "Готовый ответ ИИ",
          "expected plain assistant answer export text to be trimmed"
        );
        {
          const mdHtml = globalThis.EGE.utils.richBlocks("**Тема:** SQL JOIN\n\n* Пункт 1\n* Пункт 2\n\n---\n\n[Ссылка](/api/test)");
          assert(
            mdHtml.includes("<b>Тема:</b>") &&
            mdHtml.includes('<ul class="theory"><li>Пункт 1</li><li>Пункт 2</li></ul>') &&
            mdHtml.includes('<hr class="crs-md-hr">') &&
            mdHtml.includes('<a class="crs-md-link" href="/api/test"'),
            "expected richBlocks to format bold, asterisk lists, horizontal rule, and links"
          );
          const prevChatMsgs = stChat.chatMessages.slice();
          stChat.chatMessages = [
            { role: "user", content: "**не рендерится**", toolsCalled: [] },
            { role: "assistant", content: "Вот презентация:\n\n- **Тема:** Практика SQL JOIN\n- **Слайды:** 6", toolsCalled: [] }
          ];
          stChat.messages = stChat.chatMessages;
          envTeacherAgent.elements.get("main").innerHTML = taApi.viewTeacherAgent();
          const mdBubbleHtml = envTeacherAgent.elements.get("main").innerHTML;
          assert(
            mdBubbleHtml.includes('class="ta-msg-body is-md"') &&
            mdBubbleHtml.includes("<b>Тема:</b> Практика SQL JOIN") &&
            !mdBubbleHtml.includes("- **Тема:**"),
            "expected assistant bubble .ta-msg-body.is-md to render Markdown HTML without raw ** syntax"
          );
          stChat.chatMessages = [
            {
              role: "assistant",
              content: "Готов PDF-документ.",
              modelLabel: "Claude Opus 5.5 · XHigh",
              pdfDocument: {
                id: "pdf-demo1",
                title: "Шпаргалка SQL JOIN",
                filename: "sql-join.pdf",
                pageCount: 2,
                sizeBytes: 24576,
                downloadUrl: "/api/teacher-agent/pdfs/pdf-demo1/download"
              }
            }
          ];
          stChat.messages = stChat.chatMessages;
          const pdfCardHtml = taApi.viewTeacherAgent();
          assert(
            pdfCardHtml.includes('class="ta-pdf-card"') &&
            pdfCardHtml.includes('/api/teacher-agent/pdfs/pdf-demo1/download') &&
            pdfCardHtml.includes('inline=1') &&
            pdfCardHtml.includes('download="sql-join.pdf"') &&
            pdfCardHtml.includes("Открыть") &&
            pdfCardHtml.includes("Скачать PDF") &&
            pdfCardHtml.includes("2 стр."),
            "expected assistant message with pdfDocument to render .ta-pdf-card with Open and Download PDF links"
          );
          stChat.chatMessages = [
            {
              role: "assistant",
              content: "Готовы файлы.",
              modelLabel: "Claude Opus 5.5 · XHigh",
              generatedFiles: [
                {
                  id: "file-doc1",
                  filename: "plan.docx",
                  ext: "docx",
                  sizeBytes: 18432,
                  previewable: false,
                  downloadUrl: "/api/teacher-agent/files/file-doc1/download"
                },
                {
                  id: "file-xls1",
                  filename: "grades.xlsx",
                  ext: "xlsx",
                  sizeBytes: 12288,
                  previewable: false,
                  downloadUrl: "/api/teacher-agent/files/file-xls1/download"
                },
                {
                  id: "file-vid1",
                  filename: "demo.mp4",
                  ext: "mp4",
                  sizeBytes: 524288,
                  previewable: true,
                  downloadUrl: "/api/teacher-agent/files/file-vid1/download"
                }
              ]
            }
          ];
          stChat.messages = stChat.chatMessages;
          const genFilesHtml = taApi.viewTeacherAgent();
          assert(
            genFilesHtml.includes('class="ta-gen-files"') &&
            genFilesHtml.includes('download="plan.docx"') &&
            genFilesHtml.includes('download="grades.xlsx"') &&
            genFilesHtml.includes('class="ta-gen-media-video"') &&
            genFilesHtml.includes('download="demo.mp4"') &&
            genFilesHtml.includes('/api/teacher-agent/files/file-vid1/download'),
            "expected assistant message with generatedFiles to render .ta-gen-files cards for docx/xlsx and inline video player for mp4"
          );
          const taCore = globalThis.EGE._ta;
          const prevDocPreviews = stChat.docPreviews;
          const prevDocLightbox = stChat.docLightbox;
          stChat.docPreviews = {
            "pdf:pdf-demo1": {
              status: "ready",
              page: 1,
              collapsed: false,
              pages: [{ page: 1, url: "/api/teacher-agent/pdfs/pdf-demo1/preview/page-1.png", width: 1323, height: 1871 }]
            }
          };
          stChat.docLightbox = null;
          const stageHtml = taCore.renderDocPreviewStageHTML({
            key: "pdf:pdf-demo1",
            manifestUrl: "/api/teacher-agent/pdfs/pdf-demo1/preview",
            title: "Сводка",
            unitLabel: "page",
            totalHint: 1,
            downloadUrl: "/api/teacher-agent/pdfs/pdf-demo1/download",
            filename: "summary.pdf"
          });
          assert(
            stageHtml.includes('class="ta-doc-stage-viewport is-page"') &&
            stageHtml.includes('data-a="ta-doc-lightbox-open"') &&
            stageHtml.includes("<span>Увеличить</span>") &&
            !stageHtml.includes('data-a="ta-doc-page-prev"') &&
            !stageHtml.includes('data-a="ta-doc-page-next"'),
            "expected single-page portrait preview to use .is-page viewport, Увеличить button, and omit disabled nav arrows"
          );
          clickAction(envTeacherAgent, { a: "ta-doc-lightbox-open", key: "pdf:pdf-demo1", title: "Сводка", unit: "page", dl: "/api/teacher-agent/pdfs/pdf-demo1/download", fname: "summary.pdf" });
          assert(
            stChat.docLightbox && stChat.docLightbox.zoomMode === "zoom" && stChat.docLightbox.zoom === 1,
            "expected opening portrait lightbox to default to 100% zoom mode"
          );
          const lbHtml1 = taCore.renderDocLightboxHTML();
          assert(
            lbHtml1.includes('data-a="ta-doc-zoom-out"') &&
            lbHtml1.includes('data-a="ta-doc-zoom-reset"') &&
            lbHtml1.includes(">100%</button>") &&
            lbHtml1.includes('data-a="ta-doc-zoom-in"') &&
            lbHtml1.includes('data-a="ta-doc-zoom-fit"') &&
            lbHtml1.includes('data-a="ta-doc-zoom-toggle"'),
            "expected lightbox to render zoom controls (-, 100%, +, fit, image toggle)"
          );
          clickAction(envTeacherAgent, { a: "ta-doc-zoom-in" });
          assert(stChat.docLightbox.zoom === 1.25 && taCore.renderDocLightboxHTML().includes(">125%</button>"), "expected ta-doc-zoom-in to step zoom to 125%");
          clickAction(envTeacherAgent, { a: "ta-doc-zoom-out" });
          assert(stChat.docLightbox.zoom === 1 && taCore.renderDocLightboxHTML().includes(">100%</button>"), "expected ta-doc-zoom-out to step zoom back to 100%");
          clickAction(envTeacherAgent, { a: "ta-doc-zoom-fit" });
          const lbFitHtml = taCore.renderDocLightboxHTML();
          assert(stChat.docLightbox.zoomMode === "fit" && lbFitHtml.includes("ta-doc-lightbox-stage is-fit") && lbFitHtml.includes(">Авто</button>"), "expected ta-doc-zoom-fit to switch to fit mode");
          clickAction(envTeacherAgent, { a: "ta-doc-zoom-toggle" });
          const lbToggleHtml = taCore.renderDocLightboxHTML();
          assert(stChat.docLightbox.zoom === 1.5 && lbToggleHtml.includes(">150%</button>") && lbToggleHtml.includes("is-zoomed-in"), "expected ta-doc-zoom-toggle to zoom in to 150%");
          taApi.onKeyDown({ key: "Escape", preventDefault() {} });
          assert(stChat.docLightbox === null, "expected Escape in onKeyDown to close docLightbox");
          stChat.docPreviews = prevDocPreviews;
          stChat.docLightbox = prevDocLightbox;

          stChat.chatMessages = prevChatMsgs;
          stChat.messages = prevChatMsgs;
          envTeacherAgent.elements.get("main").innerHTML = taApi.viewTeacherAgent();
        }

        // Unified uiBlocks[] renders blocks in exact backend order and suppresses stale legacy cards not listed in uiBlocks
        {
          const prevChatMsgs2 = Array.isArray(stChat.chatMessages) ? stChat.chatMessages.slice() : [];
          const mockPdfDoc = {
            id: "pdf-uiblock-1",
            filename: "order-test.pdf",
            title: "Порядок UI-блоков",
            pageCount: 1,
            sizeBytes: 12345,
            downloadUrl: "/api/teacher-agent/pdfs/pdf-uiblock-1/download"
          };
          const mockProposal = {
            kind: "assignment",
            topic: "SQL JOIN",
            groupName: "ИС-21",
            title: "Практика по SQL JOIN",
            summary: "Предложение без расписания",
            courses: []
          };
          const mockStaleSchedule = {
            periodLabel: "Сегодня",
            uniCount: 1,
            tutorCount: 0,
            weeks: [{ key: "w1", label: "Сегодня", uniCount: 1, tutorCount: 0, days: [{ label: "Вт", items: [] }] }]
          };
          stChat.chatMessages = [
            { id: "u-uib", role: "user", content: "Сделай PDF и задание" },
            {
              id: "a-uib",
              role: "assistant",
              content: "PDF и задание готовы.",
              pdfDocument: mockPdfDoc,
              courseProposal: mockProposal,
              scheduleCard: mockStaleSchedule,
              uiBlocks: [
                { type: "pdf", data: mockPdfDoc },
                { type: "course_proposal", data: mockProposal }
              ]
            }
          ];
          stChat.messages = stChat.chatMessages;
          const orderedHtml = taApi.viewTeacherAgent();
          const pdfPos = orderedHtml.indexOf("order-test.pdf");
          const propPos = orderedHtml.indexOf("ta-prop-form");
          assert(
            pdfPos > 0 && propPos > pdfPos && !orderedHtml.includes("ta-rich-sched"),
            "expected explicit uiBlocks[] to render PDF before course_proposal and suppress stale legacy scheduleCard"
          );
          stChat.chatMessages = prevChatMsgs2;
          stChat.messages = prevChatMsgs2;
          envTeacherAgent.elements.get("main").innerHTML = taApi.viewTeacherAgent();
        }

        // Composer remains editable during busy + message queue UI (add, collapse, edit, remove)
        {
          stChat.busy = true;
          const busyHtml = taApi.viewTeacherAgent();
          const inpSliceIdx = busyHtml.indexOf('id="ta-chat-input"');
          const inpTag = inpSliceIdx >= 0 ? busyHtml.slice(inpSliceIdx, busyHtml.indexOf(">", inpSliceIdx) + 1) : "";
          assert(
            inpTag && !inpTag.includes("disabled") && busyHtml.includes('id="ta-stop-btn"'),
            "expected #ta-chat-input to stay enabled and #ta-stop-btn to render while busy"
          );

          taApi.onInput("Второе сообщение в очередь", "ta-chat-input", { taInput: "chatInput" });
          envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
          await flushMicrotasks(2);
          taApi.onInput("Третье сообщение в очередь", "ta-chat-input", { taInput: "chatInput" });
          envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "ta-chat-form" } }) }, preventDefault() {} });
          await flushMicrotasks(2);

          const queueHtml = taApi.viewTeacherAgent();
          const qKey = `chat:${stChat.activeChatSessionId || "new"}`;
          const qItems = (stChat.queuedBySession && stChat.queuedBySession[qKey]) || [];
          assert(
            stChat.chatInput === "" &&
            qItems.length === 2 &&
            queueHtml.includes('id="ta-queue-tray"') &&
            queueHtml.includes("Очередь сообщений") &&
            queueHtml.includes("Второе сообщение в очередь") &&
            queueHtml.includes("Третье сообщение в очередь") &&
            queueHtml.includes('data-a="ta-queue-send-now"') &&
            queueHtml.includes('data-a="ta-queue-edit"') &&
            queueHtml.includes('data-a="ta-queue-remove"'),
            "expected queuing while busy to populate .ta-queue-tray with controls"
          );

          clickAction(envTeacherAgent, { a: "ta-queue-toggle" });
          assert(
            taApi.viewTeacherAgent().includes("ta-queue-tray is-collapsed"),
            "expected clicking queue header to collapse queued list"
          );
          clickAction(envTeacherAgent, { a: "ta-queue-toggle" });

          const secondId = qItems[1].id;
          clickAction(envTeacherAgent, { a: "ta-queue-edit", qid: secondId });
          assert(
            stChat.chatInput === "Третье сообщение в очередь" && qItems.length === 1,
            "expected editing queued item to restore text to #ta-chat-input"
          );
          stChat.chatInput = "";

          const firstId = qItems[0].id;
          clickAction(envTeacherAgent, { a: "ta-queue-remove", qid: firstId });
          assert(
            qItems.length === 0 && !taApi.viewTeacherAgent().includes('id="ta-queue-tray"'),
            "expected removing last queued item to hide queue tray"
          );
          stChat.busy = false;
          stChat.queuedBySession = {};
          envTeacherAgent.elements.get("main").innerHTML = taApi.viewTeacherAgent();
        }

        const lastAiIdx = stChat.chatMessages.map((m) => m.role).lastIndexOf("assistant");
        if (lastAiIdx >= 0) {
          const aiBarHtml = envTeacherAgent.elements.get("main").innerHTML;
          assert(
            aiBarHtml.includes('class="ta-ai-msg-bar"') &&
            aiBarHtml.includes('data-a="ta-ai-copy"') &&
            aiBarHtml.includes('class="ta-ai-msg-time"') &&
            !aiBarHtml.includes('data-a="ta-msg-speak"') &&
            !aiBarHtml.includes('ta-msg-head-right') &&
            !aiBarHtml.includes('data-a="ta-ai-download"') &&
            !aiBarHtml.includes("ta-trace-id"),
            "expected assistant messages to render bottom-left Copy + relative time bar without Speak, Download, or trace IDs"
          );
          clickAction(envTeacherAgent, { a: "ta-ai-copy", msgIdx: String(lastAiIdx) });
          await flushMicrotasks(1);
          assert(
            String(stChat.copiedMsgKey || "").startsWith("a:") &&
            envTeacherAgent.elements.get("main").innerHTML.includes("ta-msg-act-btn is-copied"),
            "expected clicking assistant copy action to set copiedMsgKey and highlight button"
          );
          stChat.copiedMsgKey = "";
        }
        // Auto-expanding composer textarea without scrollbar up to cap
        {
          const mockTa = { style: {}, scrollTop: 0, scrollHeight: 24 };
          taApi.syncChatInputHeight(mockTa);
          assert(
            mockTa.style.height === "44px" && mockTa.style.overflowY === "hidden",
            "expected short input to stay at 44px min-height without scrollbar"
          );
          mockTa.scrollHeight = 150;
          taApi.syncChatInputHeight(mockTa);
          assert(
            mockTa.style.height === "150px" && mockTa.style.overflowY === "hidden",
            "expected medium multi-line input to grow to 150px without scrollbar"
          );
          mockTa.scrollHeight = 420;
          taApi.syncChatInputHeight(mockTa);
          assert(
            mockTa.style.height === "240px" && mockTa.style.overflowY === "auto",
            "expected very long input to cap at 240px and enable vertical scroll"
          );
        }
      }
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(1);
    }
    clickAction(envTeacherAgent, { a: "ta-perm-menu-toggle" });
    await flushMicrotasks(1);
    const taPermPopEnterHtml = envTeacherAgent.elements.get("main").innerHTML;
    const taAgentCss = [
      "frontend/styles/teacher-agent.css",
      "frontend/styles/teacher-agent-comm.css",
      "frontend/styles/teacher-agent-rail.css",
      "frontend/styles/teacher-agent-sub.css",
      "frontend/styles/teacher-agent-cards.css"
    ].map(readFileText).join("\n");
    assert(
      taPermPopEnterHtml.includes('id="ta-perm-popover"') &&
      taPermPopEnterHtml.includes('class="ta-perm-popover is-pop-enter"') &&
      taPermPopEnterHtml.indexOf('id="ta-chat-input"') < taPermPopEnterHtml.indexOf('class="ta-ag-perm-anchor"') &&
      taPermPopEnterHtml.indexOf('class="ta-ag-perm-anchor"') < taPermPopEnterHtml.indexOf('id="ta-perm-popover"') &&
      taAgentCss.includes("@keyframes ta-pop-enter") &&
      taAgentCss.includes(".ta-model-popover.is-pop-enter") &&
      taAgentCss.includes(".ta-input-stage.has-interim .ta-ag-input::placeholder") &&
      taAgentCss.includes("-webkit-text-fill-color: transparent;") &&
      taAgentCss.includes("min-height: 44px;") &&
      taAgentCss.includes("max-height: 240px;") &&
      taAgentCss.includes(".ta-rag-more") &&
      taAgentCss.includes(".ta-proposal-card.is-enrichment.is-collapsed") &&
      taAgentCss.includes(".ta-msg-act-btn") &&
      taAgentCss.includes(".ta-btn-tip.is-below") &&
      taAgentCss.includes("transform-origin: bottom left;") &&
      taAgentCss.includes("transform-origin: bottom right;"),
      "expected Turbo permissions popover anchored inside .ta-ag-perm-anchor with is-pop-enter and matching entrance/transform-origin styles"
    );
    clickAction(envTeacherAgent, { a: "ta-perm-menu-toggle" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-perm-popover"'),
      "expected toggling Turbo button again to close #ta-perm-popover"
    );
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
    await flushMicrotasks(1);
    const chatRailHtml = envTeacherAgent.elements.get("main").innerHTML;
    const chatSideTaHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    const chatSideNavHtml = envTeacherAgent.elements.get("side-nav").innerHTML;
    assert(
      chatSideTaHtml.includes('id="ta-new-chat-btn"') &&
      chatSideTaHtml.includes("Новый чат") &&
      chatSideTaHtml.indexOf('id="ta-new-chat-btn"') < chatSideTaHtml.indexOf("Чаты") &&
      !chatSideTaHtml.includes('id="ta-mode-seg"') &&
      chatRailHtml.includes('class="ta-workspace-body is-unified-side"') &&
      chatRailHtml.indexOf('class="ta-session-bar-right"') < chatRailHtml.indexOf('id="ta-mode-seg"') &&
      !chatRailHtml.includes('id="ta-session-trigger"') &&
      !chatRailHtml.includes("ta-session-new-btn") &&
      !chatRailHtml.includes("Только чтение") &&
      !chatRailHtml.includes("(только чтение)") &&
      !chatRailHtml.includes('id="ta-rail-toggle"') &&
      !chatRailHtml.includes('id="ta-entity-rail"') &&
      !chatRailHtml.includes('id="ta-rail-resizer"') &&
      !chatRailHtml.includes('id="ta-chat-search"') &&
      chatSideTaHtml.includes("Чаты") &&
      !chatSideNavHtml.includes('data-v="teacher-agent"') &&
      chatSideNavHtml.includes("Календарь") &&
      chatSideNavHtml.includes("Общение") &&
      chatSideNavHtml.includes("Ещё"),
      "expected unified sidebar in Чат mode with Календарь/Общение/Ещё, + Новый чат above Чаты in #side-ta-slot, no duplicate #ta-entity-rail, and #ta-mode-seg inside .ta-session-bar-right"
    );
    clickAction(envTeacherAgent, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("side-nav").innerHTML.includes('id="side-nav-more-list"') &&
      envTeacherAgent.elements.get("side-nav").innerHTML.includes("Заявки") &&
      envTeacherAgent.elements.get("side-nav").innerHTML.includes("Свернуть"),
      "expected side-nav-more-toggle on desktop unified sidebar to expand secondary items"
    );
    clickAction(envTeacherAgent, { a: "side-nav-more-toggle" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-workspace"') &&
      envTeacherAgent.elements.get("side-ta-slot").hidden === false &&
      envTeacherAgent.elements.get("side-ta-slot").innerHTML.includes('id="ta-new-chat-btn"'),
      "expected unified #side-ta-slot chats list to remain accessible on Календарь"
    );
    clickAction(envTeacherAgent, { a: "ta-new-session" });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-workspace"') &&
      globalThis.EGE.views.teacherAgent._state.chatMessages.length === 0,
      "expected clicking + Новый чат from Календарь to navigate back to teacher-agent with a clean thread"
    );
    const taViewState = globalThis.EGE.views.teacherAgent._state;
    const prevUsage = taViewState.usage;
    taViewState.usage = { ok: false, model: "ai-sage/GigaChat3-10B-A1.8B", error: "Превышен таймаут обращения к /usage GigaChat." };
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    const workRailHtml = envTeacherAgent.elements.get("main").innerHTML;
    const workSideTaHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    taViewState.usage = prevUsage;
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    assert(
      workRailHtml.includes('class="ta-workspace-body is-unified-side"') &&
      !workRailHtml.includes('id="ta-entity-rail"') &&
      !workRailHtml.includes('id="ta-rail-resizer"') &&
      workRailHtml.includes('id="ta-mode-seg"') &&
      workRailHtml.indexOf('class="ta-session-bar-right"') < workRailHtml.indexOf('id="ta-mode-seg"') &&
      workSideTaHtml.includes("Проекты") &&
      workSideTaHtml.includes('id="ta-new-work-btn"') &&
      workSideTaHtml.indexOf('id="ta-new-work-btn"') < workSideTaHtml.indexOf("Проекты") &&
      workSideTaHtml.includes('id="ta-proj-search-toggle"') &&
      workSideTaHtml.includes('id="ta-proj-add-btn"') &&
      !workSideTaHtml.includes('id="ta-mode-seg"') &&
      workRailHtml.includes('id="ta-composer-ctx-bar"') &&
      !workRailHtml.includes("ta-stand-bar") &&
      !workRailHtml.includes("GigaChat /usage"),
      "expected Работа mode to keep #ta-mode-seg in top-right header bar, render + Новый чат above Проекты in #side-ta-slot, and omit duplicate #ta-entity-rail"
    );
    // Проверка дерева проектов с вложенными чатами и контекстного меню композера
    const prevProjList = taViewState.data.workProjects;
    const prevWorkList = taViewState.data.workSessions;
    taViewState.data.workProjects = [
      { id: "p-ege", title: "vektor-ege", courseId: "db", color: "blue", sourceMode: "courses", files: [{ name: "plan.md", size: 120 }], isPinned: false }
    ];
    taViewState.data.workSessions = [
      { id: "w-1", title: "Review Project Eval", projectId: "p-ege", updatedAt: new Date().toISOString(), messageCount: 2 }
    ];
    taViewState.activeProjectId = "p-ege";
    taViewState.activeWorkSessionId = "w-1";
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    const projTreeHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    const projMainHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      projTreeHtml.includes("ta-proj-group") &&
      projTreeHtml.includes("ta-proj-folder-row") &&
      projTreeHtml.includes("ta-proj-chat-row") &&
      projTreeHtml.includes("Review Project Eval") &&
      projTreeHtml.includes('data-a="ta-new-project-chat"') &&
      !projMainHtml.includes('id="ta-composer-ctx-bar"'),
      "expected project folders in #side-ta-slot with nested chats and + button, and existing work chat to hide composer context bar"
    );
    clickAction(envTeacherAgent, { a: "ta-new-project-chat", id: "p-ege" });
    await flushMicrotasks(1);
    const newProjChatHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      newProjChatHtml.includes('id="ta-composer-ctx-bar"') &&
      newProjChatHtml.includes("vektor-ege") &&
      newProjChatHtml.includes("1 файл"),
      "expected new work chat in project to show composer context bar with project and 1 file chip"
    );
    // Проверка кликабельного закрепления и перетаскивания (проекты и чаты)
    taViewState.data.workProjects = [
      { id: "p-ege", title: "vektor-ege", courseId: "db", color: "blue", sourceMode: "courses", files: [{ name: "plan.md", size: 120 }], isPinned: true, sortOrder: 10 },
      { id: "p-da", title: "data-lab", courseId: "da", color: "green", sourceMode: "courses", files: [], isPinned: false, sortOrder: 20 }
    ];
    taViewState.data.workSessions = [
      { id: "w-1", title: "Review Project Eval", projectId: "p-ege", updatedAt: new Date().toISOString(), messageCount: 2, isPinned: true, sortOrder: 10 },
      { id: "w-2", title: "Second Task", projectId: "p-ege", updatedAt: new Date().toISOString(), messageCount: 1, isPinned: false, sortOrder: 20 }
    ];
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    const pinBtnHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      pinBtnHtml.includes('class="ta-pin-dot ta-pin-dot-btn is-proj-pin" data-a="ta-pin-project"') &&
      pinBtnHtml.includes('class="ta-pin-dot ta-pin-dot-btn is-work-pin" data-a="ta-pin-work"') &&
      pinBtnHtml.includes('data-drag-kind="project"') &&
      pinBtnHtml.includes('data-drag-kind="work-chat"'),
      "expected pinned projects and work chats to render directly clickable pin buttons and drag attributes"
    );
    clickAction(envTeacherAgent, { a: "ta-pin-project", id: "p-ege", pinned: "1" });
    await flushMicrotasks(1);
    assert(
      !taViewState.data.workProjects.find((p) => p.id === "p-ege").isPinned,
      "expected optimistic ta-pin-project click to unpin project immediately"
    );
    clickAction(envTeacherAgent, { a: "ta-pin-work", id: "w-1", pinned: "1" });
    await flushMicrotasks(1);
    assert(
      !taViewState.data.workSessions.find((s) => s.id === "w-1").isPinned,
      "expected optimistic ta-pin-work click to unpin work chat immediately"
    );
    await globalThis.EGE.views.teacherAgent._commitRailDrop(
      { kind: "project", id: "p-ege" },
      { kind: "project", targetId: "p-da", position: "after" }
    );
    assert(
      taViewState.data.workProjects.map((p) => p.id).join(",") === "p-da,p-ege",
      "expected _commitRailDrop to reorder projects (p-ege after p-da)"
    );
    await globalThis.EGE.views.teacherAgent._commitRailDrop(
      { kind: "work-chat", id: "w-1" },
      { kind: "work-chat", position: "into-project", targetProjectId: "p-da" }
    );
    assert(
      taViewState.data.workSessions.find((s) => s.id === "w-1").projectId === "p-da",
      "expected _commitRailDrop to move work chat into target project p-da"
    );
    await globalThis.EGE.views.teacherAgent._commitRailDrop(
      { kind: "work-chat", id: "w-1" },
      { kind: "work-chat", position: "into-ungrouped", targetProjectId: "" }
    );
    assert(
      !taViewState.data.workSessions.find((s) => s.id === "w-1").projectId &&
      envTeacherAgent.elements.get("side-ta-slot").innerHTML.includes("Без проекта"),
      "expected _commitRailDrop to move work chat into Без проекта"
    );
    const prevChatsForDrag = taViewState.data.chatSessions.slice();
    taViewState.data.chatSessions = [
      { id: "c-1", title: "Чат 1", isPinned: false, sortOrder: 10 },
      { id: "c-2", title: "Чат 2", isPinned: false, sortOrder: 20 }
    ];
    await globalThis.EGE.views.teacherAgent._commitRailDrop(
      { kind: "chat", id: "c-1" },
      { kind: "chat", targetId: "c-2", position: "after" }
    );
    assert(
      taViewState.data.chatSessions.map((c) => c.id).join(",") === "c-2,c-1",
      "expected _commitRailDrop to reorder regular chats"
    );
    // Проверка переключения в Чат по клику из #side-ta-slot находясь в Календаре
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    {
      const prevFetchSel = globalThis.fetch;
      globalThis.fetch = async (url) => ({
        ok: true,
        status: 200,
        headers: { get: () => "application/json" },
        json: async () => ({
          ok: true,
          session: { id: "c-2", title: "Чат 2" },
          messages: [{ id: "m-c2", role: "assistant", content: "Ответ в чате 2" }]
        })
      });
      try {
        clickAction(envTeacherAgent, { a: "ta-select-session", id: "c-2" });
        await flushMicrotasks(4);
      } finally {
        globalThis.fetch = prevFetchSel;
      }
    }
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-workspace"') &&
      envTeacherAgent.elements.get("main").innerHTML.includes("Ответ в чате 2") &&
      taViewState.activeChatSessionId === "c-2",
      "expected selecting a chat in #side-ta-slot while on Календарь to navigate to teacher-agent and open c-2"
    );
    // Проверка новых индикаторов сайдбара (4 точки по часовой, синяя точка непрочитанного, затухание при ховере) и кликабельных источников
    assert(
      taAgentCss.includes("@keyframes ta-rail-dot-cw") &&
      taAgentCss.includes(".ta-rail-unread-dot") &&
      taAgentCss.includes("mask-image: linear-gradient") &&
      !taAgentCss.includes("ta-rail-spin"),
      "expected teacher-agent-rail.css to define 4-dot clockwise loader, unread halo dot, and hover fade mask without ta-rail-spin"
    );
    const prevUnreadSnap = Object.assign({}, taViewState.unreadSessions || {});
    const prevBusySnap = taViewState.busy;
    const prevStreamSnap = taViewState.streamMsg;
    const prevActiveChatId = taViewState.activeChatSessionId;
    const prevActiveWorkId = taViewState.activeWorkSessionId;
    taViewState.activeChatSessionId = "c-1";
    taViewState.busy = true;
    taViewState.streamMsg = { mode: "chat", sessionId: "c-1", pendingTitle: "Чат 1", content: "" };
    taViewState.unreadSessions = { "c-2": true, "w-2": true };
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
    await flushMicrotasks(1);
    const chatDotsHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      chatDotsHtml.includes('class="ta-rail-dots-loader"') &&
      chatDotsHtml.includes("<span></span><span></span><span></span><span></span>") &&
      chatDotsHtml.includes('class="ta-rail-unread-dot"') &&
      chatDotsHtml.includes('data-unread="1"') &&
      !chatDotsHtml.includes("ta-rail-spin") &&
      !chatDotsHtml.includes("Размышляет") &&
      !chatDotsHtml.includes("сообщ."),
      "expected Chat rail to show 4-dot loader when thinking and blue unread dot without old meta line or spinner"
    );
    taViewState.activeWorkSessionId = "w-1";
    taViewState.streamMsg = { mode: "work", sessionId: "w-1", pendingTitle: "Review Project Eval", content: "" };
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    const workDotsHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      workDotsHtml.includes('class="ta-rail-dots-loader"') &&
      workDotsHtml.includes('class="ta-rail-unread-dot"') &&
      workDotsHtml.includes('data-unread="1"') &&
      !workDotsHtml.includes("ta-rail-spin") &&
      !workDotsHtml.includes("Размышляет"),
      "expected Work rail to show 4-dot loader and blue unread dot without ta-rail-spin"
    );
    taViewState.busy = prevBusySnap;
    taViewState.streamMsg = prevStreamSnap;
    taViewState.activeChatSessionId = prevActiveChatId;
    taViewState.activeWorkSessionId = prevActiveWorkId;
    taViewState.unreadSessions = prevUnreadSnap;
    const prevChatsForSrc = taViewState.chatMessages.slice();
    taViewState.chatMessages = [
      { role: "user", content: "Что сдавать по JOIN?" },
      {
        role: "assistant",
        content: "См. методичку.",
        sources: [
          { courseId: "db", docId: "db-prac-4", docTitle: "Методические указания по курсу «Базы данных»", section: "Практика 4" }
        ],
        createdAt: new Date().toISOString()
      }
    ];
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
    await flushMicrotasks(1);
    const srcChatHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      srcChatHtml.includes('data-a="ta-source-open"') &&
      srcChatHtml.includes("Методические указания по курсу «Базы данных» · Практика 4"),
      "expected assistant source citations to render as clickable ta-source-open buttons"
    );
    clickAction(envTeacherAgent, {
      a: "ta-source-open",
      docId: "db-prac-4",
      docTitle: "Методические указания по курсу «Базы данных»",
      section: "Практика 4",
      courseId: "db"
    });
    await flushMicrotasks(1);
    const srcModalHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      srcModalHtml.includes('id="ta-source-modal"') &&
      srcModalHtml.includes("Методические указания по курсу «Базы данных»") &&
      srcModalHtml.includes("Открыть в курсе"),
      "expected clicking source chip to open #ta-source-modal preview dialog"
    );
    clickAction(envTeacherAgent, { a: "ta-source-close" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('id="ta-source-modal"'),
      "expected ta-source-close to dismiss #ta-source-modal"
    );
    taViewState.chatMessages = prevChatsForSrc;
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    taViewState.data.chatSessions = prevChatsForDrag;
    taViewState.data.workProjects = [
      { id: "p-ege", title: "vektor-ege", courseId: "db", color: "blue", sourceMode: "courses", files: [{ name: "plan.md", size: 120 }], isPinned: false }
    ];
    taViewState.data.workSessions = [
      { id: "w-1", title: "Review Project Eval", projectId: "p-ege", updatedAt: new Date().toISOString(), messageCount: 2 }
    ];
    clickAction(envTeacherAgent, { a: "ta-project-search-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("side-ta-slot").innerHTML.includes('id="ta-project-search"'),
      "expected filter button to reveal #ta-project-search input"
    );
    clickAction(envTeacherAgent, { a: "ta-ctx-env-toggle" });
    await flushMicrotasks(1);
    const ctxEnvHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      ctxEnvHtml.includes('id="ta-ctx-env-popover"') &&
      ctxEnvHtml.includes("Курсы") &&
      ctxEnvHtml.includes("Remote") &&
      ctxEnvHtml.includes("Компьютер"),
      "expected #ta-ctx-env-btn to open environment picker popover"
    );
    clickAction(envTeacherAgent, { a: "ta-ctx-proj-toggle" });
    await flushMicrotasks(1);
    const ctxProjHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      ctxProjHtml.includes('id="ta-ctx-proj-popover"') &&
      ctxProjHtml.includes('id="ta-ctx-proj-search"') &&
      ctxProjHtml.includes('data-a="ta-edit-project"') &&
      ctxProjHtml.includes('data-a="ta-ctx-new-project"') &&
      ctxProjHtml.includes("Новый проект") &&
      ctxProjHtml.includes("Без проекта"),
      "expected #ta-ctx-proj-btn to open project picker popover with search, gear edit button, Новый проект, and Без проекта"
    );
    clickAction(envTeacherAgent, { a: "ta-ctx-new-project" });
    await flushMicrotasks(1);
    const projFormHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      projFormHtml.includes('id="ta-project-form"') &&
      projFormHtml.includes('id="ta-proj-title-inp"') &&
      projFormHtml.includes('data-a="ta-proj-source-mode"') &&
      projFormHtml.includes("Курсы") &&
      projFormHtml.includes("Remote") &&
      projFormHtml.includes("Компьютер") &&
      projFormHtml.includes('id="ta-proj-course-sel"') &&
      !projFormHtml.includes("<select") &&
      projFormHtml.includes("На какой курс опираться") &&
      !projFormHtml.includes('id="ta-proj-desc-inp"') &&
      !projFormHtml.includes("Краткое описание") &&
      !projFormHtml.includes('id="ta-proj-instr-inp"'),
      "expected Новый проект in composer popover to open #ta-project-form with 3 source tabs, custom course picker button, and no native select"
    );
    clickAction(envTeacherAgent, { a: "ta-proj-course-toggle" });
    await flushMicrotasks(1);
    const courseMenuHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      courseMenuHtml.includes('id="ta-proj-course-menu"') &&
      courseMenuHtml.includes('class="ta-proj-sel-opt') &&
      courseMenuHtml.includes("Без привязки к курсу") &&
      courseMenuHtml.includes("Базы данных"),
      "expected clicking course selector to open custom #ta-proj-course-menu with option rows"
    );
    clickAction(envTeacherAgent, { a: "ta-proj-course-pick", courseId: "db" });
    await flushMicrotasks(1);
    const pickedCourseHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      !pickedCourseHtml.includes('id="ta-proj-course-menu"') &&
      pickedCourseHtml.includes('<span class="ta-proj-sel-val" id="ta-proj-course-val">Базы данных</span>') &&
      taViewState.projectForm.courseId === "db",
      "expected picking course option to update trigger value, close menu, and store courseId"
    );
    clickAction(envTeacherAgent, { a: "ta-proj-source-mode", mode: "remote" });
    await flushMicrotasks(1);
    const projRemoteHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      projRemoteHtml.includes('id="ta-proj-src-remote"') &&
      projRemoteHtml.includes('id="ta-proj-files-inp"') &&
      projRemoteHtml.includes("Загрузить файлы") &&
      projRemoteHtml.includes("Google Drive") &&
      projRemoteHtml.includes("GitHub") &&
      !projRemoteHtml.includes('id="ta-proj-course-sel"'),
      "expected Remote source tab to render Загрузить файлы (#ta-proj-files-inp), Google Drive, GitHub"
    );
    clickAction(envTeacherAgent, { a: "ta-proj-source-mode", mode: "computer" });
    await flushMicrotasks(1);
    const projPcHtml = envTeacherAgent.elements.get("side-ta-slot").innerHTML;
    assert(
      projPcHtml.includes('id="ta-proj-src-computer"') &&
      projPcHtml.includes("Скачать на компьютер") &&
      projPcHtml.includes("Скачать на Mac") &&
      !projPcHtml.includes('id="ta-proj-src-remote"') &&
      !projPcHtml.includes('id="ta-proj-course-sel"'),
      "expected Компьютер source tab to render Скачать на компьютер and Скачать на Mac"
    );
    clickAction(envTeacherAgent, { a: "ta-proj-source-mode", mode: "courses" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("side-ta-slot").innerHTML.includes('id="ta-proj-course-sel"'),
      "expected switching back to Курсы tab to restore course selector"
    );
    clickAction(envTeacherAgent, { a: "ta-project-form-cancel" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("side-ta-slot").innerHTML.includes('id="ta-project-form"'),
      "expected Отмена button to close project creation form"
    );
    taViewState.data.workProjects = prevProjList;
    taViewState.data.workSessions = prevWorkList;
    taViewState.activeProjectId = "";
    taViewState.activeWorkSessionId = "";
    taViewState.projectSearchOpen = false;
    taViewState.projectSearch = "";
    clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-perm-menu-toggle" });
    await flushMicrotasks(1);
    const taPermPopHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      taPermPopHtml.includes('id="ta-perm-popover"') &&
      taPermPopHtml.includes("Разрешения") &&
      !taPermPopHtml.includes("Local Permissions") &&
      taPermPopHtml.includes("Request Review") &&
      taPermPopHtml.includes("Default") &&
      taPermPopHtml.includes("Auto") &&
      taPermPopHtml.includes("Turbo") &&
      taPermPopHtml.includes('data-tool="codeMode"') &&
      taPermPopHtml.includes("Code Mode (Python)") &&
      taPermPopHtml.includes('data-tool="workflow"') &&
      taPermPopHtml.includes("Пайплайны"),
      "expected permissions popover with Разрешения title, modes, codeMode, and workflow toggles"
    );
    clickAction(envTeacherAgent, { a: "ta-work-tool-toggle", tool: "codeMode" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('data-tool="codeMode"') &&
      envTeacherAgent.elements.get("main").innerHTML.includes('aria-checked="false"'),
      "expected ta-work-tool-toggle to toggle codeMode off"
    );
    clickAction(envTeacherAgent, { a: "ta-work-tool-toggle", tool: "codeMode" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-work-tool-toggle", tool: "workflow" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('data-tool="workflow"') &&
      envTeacherAgent.elements.get("main").innerHTML.includes('aria-checked="false"'),
      "expected ta-work-tool-toggle to toggle workflow off"
    );
    clickAction(envTeacherAgent, { a: "ta-work-tool-toggle", tool: "workflow" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-perm-pick", perm: "auto" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes(">Auto<"),
      "expected selecting Auto to update permissions trigger label"
    );
    // Drag-and-drop файлов в режимах «Работа» и «Чат»
    {
      const mkDropTarget = () => ({
        closest: (sel) => (sel === "#ta-workspace" ? { classList: { add() {}, remove() {} }, querySelector: () => null, querySelectorAll: () => [], contains: () => true } : null)
      });
      for (const dropMode of ["work", "chat"]) {
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: dropMode });
        await flushMicrotasks(1);
        let overPrevented = false;
        let dropPrevented = false;
        const droppedFile = { name: `drag_${dropMode}.sql`, type: "text/plain", size: 42 };
        envTeacherAgent.emitDoc("dragover", {
          target: mkDropTarget(),
          dataTransfer: { types: ["Files"], files: [droppedFile] },
          preventDefault() { overPrevented = true; }
        });
        envTeacherAgent.emitDoc("drop", {
          target: mkDropTarget(),
          dataTransfer: { types: ["Files"], files: [droppedFile] },
          preventDefault() { dropPrevented = true; },
          stopPropagation() {}
        });
        await flushMicrotasks(1);
        const dropHtml = envTeacherAgent.elements.get("main").innerHTML;
        const compStart = dropHtml.search(/<form class="ta-ag-composer(?=["\s])/);
        const compEnd = compStart >= 0 ? dropHtml.indexOf("</form>", compStart) : -1;
        const dropIdx = dropHtml.indexOf('id="ta-drop-overlay"');
        assert(
          overPrevented &&
          dropPrevented &&
          taViewState.pendingFiles.some((f) => f && f.name === `drag_${dropMode}.sql`) &&
          dropHtml.includes("ta-ag-files-row") &&
          dropHtml.includes(`drag_${dropMode}.sql`) &&
          compStart >= 0 && dropIdx > compStart && dropIdx < compEnd,
          `expected dragover + drop in ${dropMode} mode to attach dropped file and render #ta-drop-overlay inside .ta-ag-composer`
        );
        clickAction(envTeacherAgent, { a: "ta-clear-file", idx: "0" });
        await flushMicrotasks(1);
      }
      clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(1);
    }
    clickAction(envTeacherAgent, { a: "ta-tab", tab: "schedule" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("ИС-21") &&
      envTeacherAgent.elements.get("main").innerHTML.includes("ПИ-22"),
      "expected teacher-agent schedule tab with university groups"
    );
    clickAction(envTeacherAgent, { a: "ta-tab", tab: "courses" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("Базы данных") &&
      envTeacherAgent.elements.get("main").innerHTML.includes("Анализ данных"),
      "expected teacher-agent courses tab with Stepik-template courses"
    );
    clickAction(envTeacherAgent, { a: "ta-tab", tab: "chat" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Староста ИС-21"), "expected group student chat tab");
    clickAction(envTeacherAgent, { a: "ta-tab", tab: "journal" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Журнал публикаций"), "expected publication journal tab");
    clickAction(envTeacherAgent, { a: "auth-guest" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "go", v: "tutor-calendar" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "tc-day", dow: "3" });
    await flushMicrotasks(1);
    const calThisWeekHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      calThisWeekHtml.includes("is-today") &&
      !calThisWeekHtml.includes('id="ta-cal-widget"') &&
      calThisWeekHtml.includes("КФЕН · А-305") &&
      calThisWeekHtml.includes('data-a="tc-uni-venue-toggle"') &&
      calThisWeekHtml.includes('data-a="tc-uni-time-toggle"') &&
      calThisWeekHtml.includes("З-Б-ИВТ-23") &&
      calThisWeekHtml.includes("Практика") &&
      calThisWeekHtml.includes("Базы данных") &&
      calThisWeekHtml.includes("Написать группе") &&
      !calThisWeekHtml.includes("Перенести / Отменить") &&
      !calThisWeekHtml.includes("По расписанию недели") &&
      !calThisWeekHtml.includes("Вуз · "),
      "expected clean university lesson card (clickable time + clickable КФЕН · А-305, З-Б-ИВТ-23, Практика, Базы данных, single Написать группе button) and today marker in tutor calendar tab"
    );
    clickAction(envTeacherAgent, { a: "tc-uni-venue-toggle", id: "les-db-join", building: "КФЕН", room: "А-305" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("tc-venue-chips"),
      "expected single-row horizontal scrollable chips container for buildings"
    );
    clickAction(envTeacherAgent, { a: "tc-uni-venue-bldg", bldg: "ГУК" });
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-uni-venue-save", id: "les-db-join", slotKey: "db::ИС-21::09:00" }, elements: { building: { value: "Корпус АТФ" }, room: { value: "204" } } }) }, preventDefault() {} });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("Корпус АТФ · 204"),
      "expected inline venue editor to save custom building Корпус АТФ · 204"
    );
    clickAction(envTeacherAgent, { a: "tc-uni-time-toggle", id: "les-db-join", start: "09:00", end: "10:30" });
    await flushMicrotasks(1);
    const timeFormHtml = envTeacherAgent.elements.get("main").innerHTML;
    const cancelKeyMatch = timeFormHtml.match(/data-a="tc-uni-lesson-cancel"\s+data-key="([^"]+)"/);
    assert(cancelKeyMatch && cancelKeyMatch[1], "expected cancel key in inline time editor");
    const cancelKeyVal = cancelKeyMatch[1];
    clickAction(envTeacherAgent, { a: "tc-uni-time-preset", start: "15:50", end: "17:25" });
    envTeacherAgent.emitDoc("submit", { target: { closest: () => ({ dataset: { f: "tc-uni-time-save", id: "les-db-join", slotKey: "db::ИС-21::09:00" }, elements: { startTime: { value: "15:50" }, endTime: { value: "17:25" } } }) }, preventDefault() {} });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("15:50–17:25"),
      "expected inline time editor to update lesson time to 15:50–17:25"
    );
    clickAction(envTeacherAgent, { a: "tc-uni-lesson-cancel", key: cancelKeyVal });
    await flushMicrotasks(1);
    const cancelledHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      cancelledHtml.includes("Отменена") && cancelledHtml.includes("study-lesson-card is-past") && cancelledHtml.includes("tc-past-chat-btn"),
      "expected inline cancel action to mark lesson as Отменена and grey card/button"
    );
    clickAction(envTeacherAgent, { a: "tc-uni-lesson-restore", key: cancelKeyVal });
    await flushMicrotasks(1);
    const restoredHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !restoredHtml.includes("Отменена"),
      "expected restore action to uncancel lesson"
    );
    clickAction(envTeacherAgent, { a: "tc-cal-week-step", delta: "1" });
    await flushMicrotasks(1);
    const calNextWeekHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      calNextWeekHtml.includes("Следующая неделя") &&
      calNextWeekHtml.includes("Корпус АТФ · 204") &&
      calNextWeekHtml.includes("Базы данных") &&
      calNextWeekHtml.includes("Б-ПИ-22") &&
      !calNextWeekHtml.includes("tc-past-chat-btn"),
      "expected university lessons mapped inside next week Wednesday with persisted custom venue Корпус АТФ · 204"
    );
    clickAction(envTeacherAgent, { a: "tc-open-group-chat", course: "db", group: "З-Б-ИВТ-23" });
    await flushMicrotasks(2);
    const commGrpHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      commGrpHtml.includes('id="tc-comm-groups"') &&
      commGrpHtml.includes("comm-chat-grid") &&
      commGrpHtml.includes("has-active-thread") &&
      commGrpHtml.includes('data-a="tc-group-back"') &&
      commGrpHtml.includes('class="mc-composer"') &&
      commGrpHtml.includes('placeholder="Напишите сообщение…"') &&
      commGrpHtml.includes("З-Б-ИВТ-23") &&
      commGrpHtml.includes("Чат группы") &&
      !commGrpHtml.includes("Подойдёт ли время?") &&
      !commGrpHtml.includes("Тема 1-го урока?") &&
      !commGrpHtml.includes("Базы данных") &&
      !commGrpHtml.includes("студ.") &&
      !commGrpHtml.includes("студентов"),
      "expected Написать группе to open Общение -> Группы chat with back button, unified composer, and clean labels"
    );
    clickAction(envTeacherAgent, { a: "tc-group-fav-toggle", key: "db::ИС-21" });
    clickAction(envTeacherAgent, { a: "tc-group-subview", v: "students" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "tc-group-stu-fav-toggle", id: "stu-ivt-1" });
    await flushMicrotasks(1);
    const commStuHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      commStuHtml.includes("Айаал Семёнов") &&
      commStuHtml.includes("★ В избранном") &&
      commStuHtml.includes("Избранные (1)") &&
      !commStuHtml.includes("Староста") &&
      !commStuHtml.includes("Сдано"),
      "expected clean group student roster (no Староста or Сдано) with favorite toggles inside Общение -> Группы"
    );
    clickAction(envTeacherAgent, { a: "tc-group-back" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="tc-comm-groups"'),
      "expected tc-group-back to stay inside Общение -> Группы"
    );
    clickAction(envTeacherAgent, { a: "tc-comm-mode", v: "all" });
    await flushMicrotasks(2);
    const commAllHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      commAllHtml.includes('id="tc-comm-all"') &&
      commAllHtml.includes('data-thread-id="support:vektor"') &&
      commAllHtml.includes("Техподдержка") &&
      commAllHtml.includes("mc-support-star") &&
      commAllHtml.indexOf('data-thread-id="support:vektor"') < commAllHtml.indexOf("З-Б-ИВТ-23") &&
      commAllHtml.includes("tc-tg-grp-ico") &&
      commAllHtml.includes("З-Б-ИВТ-23") &&
      commAllHtml.includes("Алина С.") &&
      !commAllHtml.includes("tc-tg-badge") &&
      !commAllHtml.includes('id="tc-comm-mode-seg"'),
      "expected Все чаты folder to pin starred Техподдержка first, show 0 badges when unread=0, and hide total chat counts"
    );
    const commMktCss = readFileText("frontend/styles/marketplace.css");
    const commTaCss = [
      "frontend/styles/teacher-agent.css",
      "frontend/styles/teacher-agent-comm.css"
    ].map(readFileText).join("\n");
    assert(
      commAllHtml.includes('data-comm-resizer="1"') &&
      commAllHtml.includes("--comm-side-w:320px") &&
      !commMktCss.includes(".mc-thread-list .mc-thread-item + .mc-thread-item::before") &&
      !commTaCss.includes(".tc-grp-list .tc-grp-item + .tc-grp-item::before"),
      "expected Общение chat list to render draggable .comm-chat-resizer without horizontal item separator lines"
    );
    const makeCommClassList = (initial = []) => {
      const s = new Set(initial);
      return {
        add(c) { s.add(c); },
        remove(c) { s.delete(c); },
        contains(c) { return s.has(c); },
        toggle(c, force) {
          if (force === undefined) {
            if (s.has(c)) { s.delete(c); return false; }
            s.add(c); return true;
          }
          if (force) s.add(c); else s.delete(c);
          return !!force;
        }
      };
    };
    const mockCommVars = {};
    const mockCommResizerEl = {
      dataset: { commResizer: "1" },
      attrs: {},
      classList: makeCommClassList(["comm-chat-resizer"]),
      setAttribute(k, v) { this.attrs[k] = String(v); },
      closest(sel) {
        if (sel === '[data-comm-resizer="1"]') return this;
        if (sel === ".comm-chat-grid") return mockCommGridEl;
        return null;
      }
    };
    const mockCommGridEl = {
      classList: makeCommClassList(["card", "comm-chat-grid", "tc-tg-unified-grid", "has-active-thread"]),
      style: { setProperty(k, v) { mockCommVars[k] = String(v); } },
      getBoundingClientRect() { return { left: 0, right: 960, width: 960, height: 700 }; },
      querySelector(sel) { return sel === '[data-comm-resizer="1"]' ? mockCommResizerEl : null; }
    };
    envTeacherAgent.emitDoc("pointerdown", { target: mockCommResizerEl, pointerType: "mouse", button: 0, pointerId: 95, clientX: 320, preventDefault() {}, stopPropagation() {} });
    envTeacherAgent.emitDoc("pointermove", { pointerType: "mouse", pointerId: 95, clientX: 440, preventDefault() {} });
    envTeacherAgent.emitDoc("pointerup", { pointerType: "mouse", pointerId: 95, clientX: 440 });
    assert(
      mockCommVars["--comm-side-w"] === "440px" &&
      envTeacherAgent.lsMap["vektor-ege:comm-side-w"] === "440",
      "expected dragging .comm-chat-resizer right to widen chat sidebar to 440px and persist in localStorage"
    );
    envTeacherAgent.emitDoc("pointerdown", { target: mockCommResizerEl, pointerType: "mouse", button: 0, pointerId: 96, clientX: 440, preventDefault() {}, stopPropagation() {} });
    envTeacherAgent.emitDoc("pointermove", { pointerType: "mouse", pointerId: 96, clientX: 110, preventDefault() {} });
    envTeacherAgent.emitDoc("pointerup", { pointerType: "mouse", pointerId: 96, clientX: 110 });
    assert(
      mockCommVars["--comm-side-w"] === "76px" &&
      mockCommGridEl.classList.contains("is-side-compact") &&
      envTeacherAgent.lsMap["vektor-ege:comm-side-w"] === "76",
      "expected dragging .comm-chat-resizer far left (<165px) to collapse chat sidebar to 76px compact avatar mode"
    );
    envTeacherAgent.emitDoc("dblclick", { target: mockCommResizerEl });
    assert(
      mockCommVars["--comm-side-w"] === "320px" &&
      !mockCommGridEl.classList.contains("is-side-compact") &&
      !envTeacherAgent.lsMap["vektor-ege:comm-side-w"],
      "expected dblclick on .comm-chat-resizer to reset chat sidebar width to 320px"
    );
    const alinaThBefore = (globalThis.EGE.views.messenger.listThreads() || []).find((t) => t && String(t.counterpartName || "").includes("Алина"));
    if (alinaThBefore) {
      globalThis.EGE.views.messenger.onRealtimeEvent({
        eventType: "chat.message",
        payload: {
          threadId: alinaThBefore.threadId,
          message: {
            id: "rt-msg-unread-badge-check",
            threadId: alinaThBefore.threadId,
            senderRole: "student",
            senderName: "Алина С.",
            body: "Проверка счётчика непрочитанных",
            createdAt: new Date(Date.now() + 5000).toISOString()
          }
        }
      });
      await flushMicrotasks(2);
      const unreadRailHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        (unreadRailHtml.match(/class="tc-tg-badge num is-accent">1</g) || []).length === 3,
        "expected unread chat to show badge 1 only on Все чаты, Ученики, and Непрочитанные folders"
      );
      clickAction(envTeacherAgent, { a: "tc-tg-open-thread", threadId: alinaThBefore.threadId });
      await flushMicrotasks(2);
    }
    clickAction(envTeacherAgent, { a: "tc-tg-open-thread", threadId: "support:vektor" });
    await flushMicrotasks(2);
    const supportOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      supportOpenHtml.includes("mc-support-pin-pill") &&
      supportOpenHtml.includes("mc-sup-welcome") &&
      supportOpenHtml.includes("Техподдержка Вектор") &&
      supportOpenHtml.includes("mc-tg-fast-bar") &&
      !supportOpenHtml.includes("Ответ будет быстрее, если написать напрямую в Telegram @willagex"),
      "expected opening Техподдержка chat to render pinned badge, Telegram fast-response bar, and welcome card"
    );
    const prevSupFetch = globalThis.fetch;
    globalThis.fetch = async (url, init) => {
      const mkSup = (body) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
      if (url === "/api/support/messages" && init && init.method === "POST") {
        const b = JSON.parse(init.body || "{}");
        return mkSup({ ok: true, thread: { id: "sup-ta-1", code: "#SUP-1" }, message: { id: "m-sup-ta-1", body: b.body || "Тестовый вопрос в поддержку", createdAt: new Date().toISOString() } });
      }
      return mkSup({ ok: true, messages: [] });
    };
    try {
      await globalThis.EGE.views.messenger.sendMessage("support:vektor", "Тестовый вопрос в поддержку");
      await flushMicrotasks(4);
    } finally {
      globalThis.fetch = prevSupFetch;
    }
    const supportSentHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      supportSentHtml.includes("Тестовый вопрос в поддержку") &&
      (supportSentHtml.includes("обращение получено техподдержкой Вектор") || supportSentHtml.includes("передано в техподдержку Вектор")),
      "expected anyone (including tutor/guest) to be able to message Техподдержка immediately"
    );
    const allGroupsForSwitch = (globalThis.EGE.views.teacherAgent && typeof globalThis.EGE.views.teacherAgent.getGroupsCatalog === "function")
      ? (globalThis.EGE.views.teacherAgent.getGroupsCatalog() || [])
      : [];
    const switchTargetGroup = allGroupsForSwitch[0];
    assert(switchTargetGroup && switchTargetGroup.key, "expected at least one group in Все чаты for switch regression");
    clickAction(envTeacherAgent, { a: "tc-group-select", key: switchTargetGroup.key });
    await flushMicrotasks(2);
    const afterSupportGroupHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      afterSupportGroupHtml.includes('id="tc-comm-all"') &&
      afterSupportGroupHtml.includes(switchTargetGroup.displayName) &&
      afterSupportGroupHtml.includes("tc-grp-pane") &&
      !afterSupportGroupHtml.includes("mc-support-pin-pill"),
      "expected clicking a group while Техподдержка is open to switch out of Техподдержка"
    );
    clickAction(envTeacherAgent, { a: "tc-tg-open-thread", threadId: "support:vektor" });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("mc-support-pin-pill"),
      "expected clicking Техподдержка after a group to switch back to Техподдержка"
    );
    if (alinaThBefore) {
      clickAction(envTeacherAgent, { a: "tc-tg-open-thread", threadId: alinaThBefore.threadId });
      await flushMicrotasks(2);
      const afterSupportStudentHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        afterSupportStudentHtml.includes("Алина С.") &&
        !afterSupportStudentHtml.includes("mc-support-pin-pill"),
        "expected clicking a student while Техподдержка is open to switch to student chat"
      );
      clickAction(envTeacherAgent, { a: "tc-group-select", key: switchTargetGroup.key });
      await flushMicrotasks(2);
      clickAction(envTeacherAgent, { a: "mc-open-thread", threadId: alinaThBefore.threadId, mcMode: "page" });
      await flushMicrotasks(2);
      const afterGroupMcOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        afterGroupMcOpenHtml.includes('id="tc-comm-all"') &&
        afterGroupMcOpenHtml.includes("Алина С.") &&
        !afterGroupMcOpenHtml.includes("tc-grp-pane"),
        "expected mc-open-thread to switch Все чаты from an active group to the student thread"
      );
    }
    clickAction(envTeacherAgent, { a: "tc-comm-mode", v: "fav" });
    await flushMicrotasks(2);
    const commFavHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      commFavHtml.includes('id="tc-comm-fav"') &&
      commFavHtml.includes("ИС-21"),
      "expected Избранное folder to list starred groups/chats"
    );
    clickAction(envTeacherAgent, { a: "tc-stu-chat", id: "stu-pi-1", name: "Алёна Егорова", exam: "Б-ПИ-22" });
    await flushMicrotasks(2);
    const stuDirectChatHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      stuDirectChatHtml.includes("Алёна Егорова") &&
      stuDirectChatHtml.includes("Б-ПИ-22") &&
      !stuDirectChatHtml.includes(">Диалог<") &&
      !stuDirectChatHtml.includes("mc-lesson-bar") &&
      !stuDirectChatHtml.includes("Подойдёт ли время?") &&
      !stuDirectChatHtml.includes("Тема 1-го урока?") &&
      !stuDirectChatHtml.includes("Давайте в Телемосте"),
      "expected direct chat with group student to omit Диалог chip, duplicate group lesson bar, and quick-reply chips"
    );
    clickAction(envTeacherAgent, { a: "go", v: "tutor-courses" });
    await flushMicrotasks(2);
    const cbCatalogHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      cbCatalogHtml.includes('id="ta-course-builder"') &&
      cbCatalogHtml.includes('id="cb-filter-open-btn"') &&
      cbCatalogHtml.includes('data-a="ta-course-filter-open"') &&
      cbCatalogHtml.includes('id="cb-quick-rail"') &&
      cbCatalogHtml.includes('id="cb-course-search"') &&
      cbCatalogHtml.includes("Фильтры") &&
      cbCatalogHtml.includes("Базы данных") &&
      cbCatalogHtml.includes("Анализ данных") &&
      cbCatalogHtml.includes("VK-DEMO01") &&
      cbCatalogHtml.includes("модул") &&
      cbCatalogHtml.includes("тем") &&
      cbCatalogHtml.includes("Открыть →") &&
      !cbCatalogHtml.includes("Открыть ИИ") &&
      !cbCatalogHtml.includes("Демо-стенд Кейса"),
      "expected Tutor Course Catalog with Поиск-style Фильтры quick rail, search bar, course rows, and zero AI-assistant/stand clutter"
    );
    clickAction(envTeacherAgent, { a: "ta-course-filter-open" });
    await flushMicrotasks(1);
    const cbFilterOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      cbFilterOpenHtml.includes('id="cb-filter-modal-title"') &&
      cbFilterOpenHtml.includes("Фильтры курсов") &&
      cbFilterOpenHtml.includes("ЕГЭ / ОГЭ") &&
      cbFilterOpenHtml.includes("IT и анализ данных") &&
      cbFilterOpenHtml.includes("Творчество и вокал") &&
      cbFilterOpenHtml.includes("Вокал / Гитара") &&
      cbFilterOpenHtml.includes('id="cb-sdo-cat-btn"'),
      "expected ta-course-filter-open to open Фильтры курсов sheet with universal categories, directions, and SDO SVFU picker"
    );
    clickAction(envTeacherAgent, { a: "ta-course-cat", v: "it" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Анализ данных"), "expected IT category filter to keep Анализ данных");
    clickAction(envTeacherAgent, { a: "ta-course-cat", v: "creative" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("По выбранным фильтрам курсы не найдены."), "expected creative filter with no vocal courses to show empty state");
    clickAction(envTeacherAgent, { a: "ta-course-filter-reset" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Базы данных") && envTeacherAgent.elements.get("main").innerHTML.includes("Анализ данных"), "expected ta-course-filter-reset to restore all courses");
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-toggle" });
    await flushMicrotasks(1);
    const sdoMenuOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      sdoMenuOpenHtml.includes('id="cb-sdo-cat-popover"') &&
      sdoMenuOpenHtml.includes("Педагогический институт") &&
      sdoMenuOpenHtml.includes("Институт математики и информатики") &&
      sdoMenuOpenHtml.includes("ИОТ СВФУ 2026"),
      "expected ta-sdo-menu-toggle to open animated SDO popover with institutes"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-enter", path: "Педагогический институт" });
    await flushMicrotasks(1);
    const sdoSubFwdHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      sdoSubFwdHtml.includes("is-slide-fwd") &&
      sdoSubFwdHtml.includes('data-a="ta-sdo-menu-back"') &&
      sdoSubFwdHtml.includes("Бакалавриат"),
      "expected ta-sdo-menu-enter to slide forward into Бакалавриат"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-back" });
    await flushMicrotasks(1);
    const sdoSubBackHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      sdoSubBackHtml.includes("is-slide-back") &&
      sdoSubBackHtml.includes("Институт математики и информатики"),
      "expected ta-sdo-menu-back to slide back to SDO root list"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-enter", path: "Институт математики и информатики" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-enter", path: "Институт математики и информатики / Бакалавриат" });
    await flushMicrotasks(1);
    const sdoYearsHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      sdoYearsHtml.includes("1 курс") &&
      sdoYearsHtml.includes("4 курс") &&
      !sdoYearsHtml.includes("09.03.04 Программная инженерия"),
      "expected Бакалавриат to go straight to 1–4 курс without FGOS direction level"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-menu-enter", path: "Институт математики и информатики / Бакалавриат / 4 курс" });
    await flushMicrotasks(1);
    const sdoSubjListHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      sdoSubjListHtml.includes("Предметы") &&
      sdoSubjListHtml.includes('data-a="ta-sdo-course-pick"') &&
      sdoSubjListHtml.includes('data-id="da"') &&
      sdoSubjListHtml.includes("Анализ данных"),
      "expected 4 курс menu level to list Предметы including Анализ данных"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-course-pick", id: "da", path: "Институт математики и информатики / Бакалавриат / 4 курс" });
    await flushMicrotasks(1);
    const daOpenedHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      daOpenedHtml.includes('class="cb-sdo-crumbs-wrap"') &&
      daOpenedHtml.includes('class="cb-sdo-crumbs"') &&
      daOpenedHtml.includes('data-sdo-crumbs="1"') &&
      daOpenedHtml.includes('data-crumb-mid="1"') &&
      daOpenedHtml.includes('data-crumb-ellipsis="1"') &&
      daOpenedHtml.includes('class="cb-sdo-crumb-item is-tail"') &&
      daOpenedHtml.includes("Институт математики и информатики") &&
      daOpenedHtml.includes("Бакалавриат") &&
      daOpenedHtml.includes("4 курс") &&
      daOpenedHtml.includes("Анализ данных") &&
      daOpenedHtml.includes('data-a="ta-sdo-crumb-go"'),
      "expected ta-sdo-course-pick to open Анализ данных with full single-line Курсы > ... > Предмет breadcrumbs"
    );
    const makeMidNode = (label, role, w) => ({
      hidden: false,
      _w: w,
      dataset: { crumbMid: "1", crumbLabel: label, crumbRole: role },
      getAttribute: (k) => (k === "data-crumb-mid" ? "1" : null)
    });
    const mockMids = [
      makeMidNode("Цифровая кафедра СВФУ", "cat", 180),
      makeMidNode("Анализ данных и Python", "cat", 180),
      makeMidNode("Практический Python", "course", 170)
    ];
    const mockDotsBtn = {
      title: "",
      attrs: {},
      setAttribute(k, v) { this.attrs[k] = v; }
    };
    const mockEllipsis = {
      hidden: true,
      _w: 36,
      dataset: { crumbEllipsis: "1" },
      querySelector: (sel) => (sel === ".cb-sdo-crumb-dots" ? mockDotsBtn : null)
    };
    const mockNav = {
      clientWidth: 900,
      _baseW: 240,
      parentNode: { querySelector: () => null },
      classList: { add() {}, remove() {} },
      insertBefore() {},
      querySelector: (sel) => (sel === '[data-crumb-ellipsis="1"]' ? mockEllipsis : null),
      querySelectorAll: (sel) => (sel === '[data-crumb-mid="1"]' ? mockMids : []),
      get scrollWidth() {
        let total = this._baseW;
        for (const m of mockMids) { if (!m.hidden) total += m._w; }
        if (!mockEllipsis.hidden) total += mockEllipsis._w;
        return total;
      }
    };
    globalThis.EGE._ta.fitSdoCrumbsEl(mockNav);
    assert(mockEllipsis.hidden === true && mockMids.every((m) => !m.hidden), "expected wide crumbs to show all segments without ellipsis");
    mockNav.clientWidth = 650;
    globalThis.EGE._ta.fitSdoCrumbsEl(mockNav);
    assert(
      mockEllipsis.hidden === false &&
      mockMids[0].hidden === false &&
      mockMids[1].hidden === true &&
      mockMids[2].hidden === false &&
      mockDotsBtn.title === "Анализ данных и Python",
      "expected moderate overflow to collapse middle category first into ellipsis"
    );
    mockNav.clientWidth = 460;
    globalThis.EGE._ta.fitSdoCrumbsEl(mockNav);
    assert(
      mockEllipsis.hidden === false &&
      mockMids[0].hidden === true &&
      mockMids[1].hidden === true &&
      mockMids[2].hidden === false &&
      mockDotsBtn.title === "Цифровая кафедра СВФУ › Анализ данных и Python",
      "expected tighter overflow to collapse both category middle segments into ellipsis while keeping course visible"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-crumb-go", path: "" });
    await flushMicrotasks(1);
    const dbLeafPath = "Педагогический институт / Бакалавриат / 4 курс";
    clickAction(envTeacherAgent, { a: "ta-sdo-select", path: dbLeafPath });
    await flushMicrotasks(1);
    const sdoLeafHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !sdoLeafHtml.includes('id="cb-sdo-cat-popover"') &&
      sdoLeafHtml.includes('class="cb-sdo-crumbs"') &&
      sdoLeafHtml.includes("4 курс") &&
      sdoLeafHtml.includes("Базы данных") &&
      !sdoLeafHtml.includes(">Анализ данных<"),
      "expected ta-sdo-select to close popover, show breadcrumbs, and filter courses to Базы данных"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-info-toggle", id: "db" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('class="cb-sdo-row-info"'),
      "expected clicking info (i) button to expand course description details inline"
    );
    clickAction(envTeacherAgent, { a: "ta-sdo-select", path: "" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-course-form-toggle" });
    await flushMicrotasks(1);
    const creatorOverviewHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      creatorOverviewHtml.includes('id="cb-creator"') &&
      creatorOverviewHtml.includes('id="cb-nc-subject-quick"') &&
      !creatorOverviewHtml.includes('data-a="ta-nc-subject-pick"') &&
      !creatorOverviewHtml.includes("Иностранные языки") &&
      creatorOverviewHtml.includes("Базовый модуль") &&
      creatorOverviewHtml.includes("crs-mod") &&
      creatorOverviewHtml.includes("crs-trow") &&
      creatorOverviewHtml.includes("Модуль 1 · Основы курса") &&
      creatorOverviewHtml.includes('class="crs-mod-head cb-ghost-mod" data-a="ta-mod-add"') &&
      creatorOverviewHtml.includes('class="crs-trow cb-ghost-topic" data-a="ta-topic-add"') &&
      !creatorOverviewHtml.includes("data-cb-topic-file-upload") &&
      !creatorOverviewHtml.includes("cb-topic-attach-btn") &&
      !creatorOverviewHtml.includes("+ Добавить модуль") &&
      !creatorOverviewHtml.includes(">+ Тема<") &&
      !creatorOverviewHtml.includes("ЕГЭ") &&
      !creatorOverviewHtml.includes("ОГЭ"),
      "expected Create Course studio to render identical Modules & Topics syllabus with blue ghost module/topic cards instead of top add buttons"
    );
    const mCreateTopic = /data-a="ta-topic-open" data-topic-id="([^"]+)"/.exec(creatorOverviewHtml);
    assert(Boolean(mCreateTopic), "expected clickable topic row in Create Course syllabus");
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: mCreateTopic[1] });
    await flushMicrotasks(1);
    const createTopicHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      createTopicHtml.includes("crs-step-strip") &&
      createTopicHtml.includes('id="cb-lesson-form"') &&
      createTopicHtml.includes('data-cb-file-upload="1"') &&
      createTopicHtml.includes("Запомните сразу") &&
      createTopicHtml.includes('data-ta-input="nsCalloutTitle"') &&
      createTopicHtml.includes('id="cb-ns-co-text"') &&
      createTopicHtml.includes('data-ta-md-live="nsCalloutText"') &&
      !createTopicHtml.includes("Как увидит ученик") &&
      !createTopicHtml.includes('id="cb-step-live-preview"'),
      "expected Create Course topic studio to render full-width Theory editor with Запомните сразу without duplicate side preview column"
    );
    clickAction(envTeacherAgent, { a: "ta-nc-step", step: "2" });
    await flushMicrotasks(1);
    const creatorStep2Html = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      creatorStep2Html.includes("Практический интенсив") &&
      creatorStep2Html.includes("С чистого листа") &&
      creatorStep2Html.includes("По коду приглашения") &&
      !creatorStep2Html.includes('id="cb-nc-code"') &&
      !creatorStep2Html.includes("ЕГЭ") &&
      !creatorStep2Html.includes("ОГЭ"),
      "expected Create Course settings tab with universal presets and access options"
    );
    clickAction(envTeacherAgent, { a: "ta-course-form-toggle" });
    clickAction(envTeacherAgent, { a: "ta-course-select", id: "db" });
    await flushMicrotasks(1);
    const wsHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      wsHtml.includes("← Все курсы") &&
      wsHtml.includes("Глазами ученика") &&
      !wsHtml.includes("cb-code-tag") &&
      !wsHtml.includes("Код для учеников:") &&
      wsHtml.includes("Код курса:") &&
      wsHtml.includes('data-a="ta-copy-invite"') &&
      wsHtml.includes('data-a="ta-regen-invite"') &&
      wsHtml.includes("Модули и темы (3)") &&
      wsHtml.includes("Модуль 1 · Основы SQL и объединения") &&
      wsHtml.includes("Модуль 2 · Проектирование и индексы") &&
      !wsHtml.includes("crs-trow-code") &&
      !wsHtml.includes("№1") &&
      !wsHtml.includes("№2") &&
      !wsHtml.includes("№3") &&
      wsHtml.includes('class="cb-topic-row-line cb-ghost-topic-line"') &&
      wsHtml.includes('cb-ghost-title">Новая тема<') &&
      wsHtml.includes('class="crs-mod-head cb-ghost-mod" data-a="ta-mod-add"') &&
      wsHtml.includes('class="crs-trow cb-ghost-topic" data-a="ta-topic-add"') &&
      wsHtml.includes('data-a="ta-mod-delete"') &&
      wsHtml.includes('data-topic-grip="db-t-join"') &&
      wsHtml.includes('data-a="ta-topic-edit-open" data-topic-id="db-t-join"') &&
      wsHtml.includes('data-a="ta-topic-delete" data-topic-id="db-t-join"') &&
      !wsHtml.includes('id="cb-topic-search"') &&
      !wsHtml.includes("Поиск темы или модуля") &&
      !wsHtml.includes("+ Добавить модуль") &&
      !wsHtml.includes(">+ Тема<") &&
      wsHtml.includes("Материалы (") &&
      wsHtml.includes("Настройки") &&
      !wsHtml.includes("ЕГЭ") &&
      !wsHtml.includes("ОГЭ") &&
      !wsHtml.includes("ФИПИ") &&
      wsHtml.includes('class="cb-hero-top"') &&
      !wsHtml.includes('class="cb-hero-meta"') &&
      wsHtml.indexOf('class="cb-hero-title"') >= 0 &&
      wsHtml.indexOf('class="cb-hero-title"') < wsHtml.indexOf('class="cb-group-pills"'),
      "expected full-width Edit Course Studio with aligned blue ghost cards, zero topic numbers, no syllabus search, module/topic delete ×, topic grip, inline pencil, and title placed on top hero row before group pills"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-add", mod: "db-m1" });
    await flushMicrotasks(2);
    const afterTopicAddHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      afterTopicAddHtml.includes('id="cb-syllabus-body"') &&
      afterTopicAddHtml.includes("Модули и темы (4)") &&
      afterTopicAddHtml.includes('<span class="crs-trow-title is-placeholder">Без названия</span>'),
      "expected clicking blue ghost topic card to materialize empty-title topic with placeholder label in syllabus"
    );
    const addedSegs = afterTopicAddHtml.split('data-topic-drag-id="').slice(1);
    const addedSeg = addedSegs.find((seg) => seg.includes('<span class="crs-trow-title is-placeholder">Без названия</span>'));
    assert(Boolean(addedSeg), "expected newly materialized topic to have data-topic-drag-id");
    const addedTid = addedSeg.split('"')[0];
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: addedTid });
    await flushMicrotasks(1);
    const emptyTopicHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      emptyTopicHtml.includes('data-ta-input="topicTitle" value="" placeholder="Название темы"') &&
      emptyTopicHtml.includes('id="cb-ns-title" data-ta-input="nsTitle" value=""') &&
      !emptyTopicHtml.includes("Новый теоретический блок") &&
      !emptyTopicHtml.includes("Кратко объясните главное правило") &&
      !emptyTopicHtml.includes("cb-bullets-list") &&
      !emptyTopicHtml.includes("cb-callout-editor"),
      "expected opening newly created topic to have empty topic title, empty step title, empty body, and collapsed optional blocks"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-close" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-edit-open", topicId: addedTid });
    await flushMicrotasks(1);
    const topicEditHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      topicEditHtml.includes('crs-trow is-inline-editing') &&
      topicEditHtml.includes('id="cb-inline-topic-title"') &&
      topicEditHtml.includes('data-ta-input="inlineTopicTitle" value="" placeholder="Название темы"') &&
      !topicEditHtml.includes('id="cb-inline-topic-code"') &&
      topicEditHtml.includes('data-a="ta-topic-edit-save"') &&
      !topicEditHtml.includes("cb-topic-inline-edit") &&
      !topicEditHtml.includes("Сохранить тему"),
      "expected clicking topic pencil to open in-place colored row editor with empty value and without duplicate card below"
    );
    globalThis.EGE.views.teacherAgent.onInput("Переименованная тема", "cb-inline-topic-title", { taInput: "inlineTopicTitle" });
    clickAction(envTeacherAgent, { a: "ta-topic-edit-save", topicId: addedTid });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("Переименованная тема"),
      "expected saving inline topic rename to update topic title in syllabus"
    );
    await globalThis.EGE._ta.reorderCourseTopic(addedTid, "db-m1", 0);
    await flushMicrotasks(2);
    const afterReorderHtml = envTeacherAgent.elements.get("main").innerHTML;
    const sylIdx = afterReorderHtml.indexOf('id="cb-syllabus-body"');
    assert(
      sylIdx >= 0 &&
      afterReorderHtml.indexOf("Переименованная тема", sylIdx) > sylIdx &&
      afterReorderHtml.indexOf("Переименованная тема", sylIdx) < afterReorderHtml.indexOf("SQL JOIN: INNER и LEFT JOIN", sylIdx),
      "expected reorderCourseTopic to move topic ahead of SQL JOIN: INNER и LEFT JOIN"
    );
    await globalThis.EGE._ta.reorderCourseTopic(addedTid, "db-m1", 1, { isFinalIdx: true });
    await flushMicrotasks(2);
    const afterSwapDownHtml = envTeacherAgent.elements.get("main").innerHTML;
    const sylDownIdx = afterSwapDownHtml.indexOf('id="cb-syllabus-body"');
    assert(
      sylDownIdx >= 0 &&
      afterSwapDownHtml.indexOf("SQL JOIN: INNER и LEFT JOIN", sylDownIdx) < afterSwapDownHtml.indexOf("Переименованная тема", sylDownIdx),
      "expected isFinalIdx=true moving down across adjacent row (0 -> 1) to place Переименованная тема after SQL JOIN"
    );
    await globalThis.EGE._ta.reorderCourseTopic(addedTid, "db-m2", 0, { isFinalIdx: true });
    await flushMicrotasks(2);
    const afterCrossModHtml = envTeacherAgent.elements.get("main").innerHTML;
    const mod2Idx = afterCrossModHtml.indexOf('data-mod-id="db-m2"');
    assert(
      mod2Idx >= 0 &&
      afterCrossModHtml.indexOf("Переименованная тема", mod2Idx) > mod2Idx,
      "expected cross-module reorderCourseTopic to move topic into Модуль 2"
    );
    await globalThis.EGE._ta.reorderCourseTopic(addedTid, "db-m1", 0, { isFinalIdx: true });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-delete", topicId: addedTid });
    await flushMicrotasks(2);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes("Переименованная тема") &&
      envTeacherAgent.elements.get("main").innerHTML.includes("Модули и темы (3)"),
      "expected topic delete × to remove topic cleanly"
    );

    // Скрытие и раскрытие темы и модуля (для участников курса и предпросмотра «Глазами ученика»)
    const preVisHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      preVisHtml.includes('data-a="ta-mod-toggle-hide" data-mod="db-m1"') &&
      preVisHtml.includes('data-a="ta-mod-toggle-hide" data-mod="db-m2"') &&
      preVisHtml.includes('data-a="ta-topic-toggle-hide" data-topic-id="db-t-join"') &&
      preVisHtml.includes('data-a="ta-topic-toggle-hide" data-topic-id="db-t-agg"'),
      "expected hide/show eye buttons on every module and topic in Course Builder"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-toggle-hide", topicId: "db-t-agg" });
    await flushMicrotasks(2);
    const topicHiddenHtml = envTeacherAgent.elements.get("main").innerHTML;
    const dbCourseAfterTopicHide = globalThis.EGE._ta.getActiveStudioCourse();
    assert(
      dbCourseAfterTopicHide.templateSteps.some((s) => s.topicId === "db-t-agg" && s.topicHidden === true) &&
      topicHiddenHtml.includes('cb-topic-row-wrap is-hidden-student" data-topic-drag-id="db-t-agg"') &&
      topicHiddenHtml.includes("Скрыта") &&
      topicHiddenHtml.includes('data-a="ta-topic-toggle-hide" data-topic-id="db-t-agg" aria-pressed="true"'),
      "expected hiding a topic to set topicHidden=true and show Скрыта badge in builder"
    );
    clickAction(envTeacherAgent, { a: "ta-mod-toggle-hide", mod: "db-m2" });
    await flushMicrotasks(2);
    const modHiddenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbCourseAfterTopicHide.templateSteps.every((s) => (s.moduleId === "db-m2" ? s.moduleHidden === true : true)) &&
      modHiddenHtml.includes('crs-mod is-hidden-student" data-mod-id="db-m2"') &&
      modHiddenHtml.includes("Скрыт") &&
      modHiddenHtml.includes('data-a="ta-mod-toggle-hide" data-mod="db-m2" aria-pressed="true"'),
      "expected hiding a module to set moduleHidden=true on its steps and show Скрыт badge in builder"
    );

    // Новая тема внутри скрытого модуля наследует moduleHidden=true, а редактирование шага сохраняет флаги видимости
    clickAction(envTeacherAgent, { a: "ta-topic-add", mod: "db-m2" });
    await flushMicrotasks(2);
    const inheritedStep = dbCourseAfterTopicHide.templateSteps.find((s) => s.moduleId === "db-m2" && !s.topicTitle);
    assert(
      inheritedStep && inheritedStep.moduleHidden === true,
      "expected adding a new topic inside hidden module db-m2 to inherit moduleHidden=true"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-delete", topicId: inheritedStep.topicId });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: "db-t-agg" });
    await flushMicrotasks(1);
    const openedHiddenTopicHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      openedHiddenTopicHtml.includes('data-a="ta-topic-toggle-hide" data-topic-id="db-t-agg" aria-pressed="true"') &&
      globalThis.EGE._ta.buildStepPayloadFromEditor().topicHidden === true,
      "expected opened hidden topic editor to preserve topicHidden=true on buildStepPayloadFromEditor()"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-close" });
    await flushMicrotasks(1);

    // В режиме «Глазами ученика» скрытая тема и скрытый модуль не отображаются
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);
    const studentPreviewHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      studentPreviewHtml.includes("SQL JOIN: INNER и LEFT JOIN") &&
      !studentPreviewHtml.includes("Группировка GROUP BY и HAVING") &&
      !studentPreviewHtml.includes("Проектирование и индексы") &&
      !studentPreviewHtml.includes("Первичные ключи и индексы таблиц") &&
      studentPreviewHtml.includes("0/1 тем"),
      "expected student preview («Глазами ученика») to omit hidden topic and hidden module"
    );
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);

    // Раскрываем обратно тему и модуль и убеждаемся, что видимость восстановлена
    clickAction(envTeacherAgent, { a: "ta-topic-toggle-hide", topicId: "db-t-agg" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-mod-toggle-hide", mod: "db-m2" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);
    const restoredPreviewHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      restoredPreviewHtml.includes("Группировка GROUP BY и HAVING") &&
      restoredPreviewHtml.includes("Первичные ключи и индексы таблиц") &&
      restoredPreviewHtml.includes("0/3 тем"),
      "expected unhiding module and topic to restore them in student preview"
    );
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-mod-add" });
    await flushMicrotasks(2);
    const afterModAddHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      afterModAddHtml.includes("Модули и темы (4)") &&
      afterModAddHtml.includes('<span class="crs-mod-title">Модуль 3</span>') &&
      !afterModAddHtml.includes("Модуль 3 · Новый модуль 3") &&
      afterModAddHtml.includes("Модуль 4 · Новый модуль 4"),
      "expected clicking blue ghost module card to materialize unnamed module in-place with next ghost module"
    );
    const modSegs = afterModAddHtml.split('data-mod-id="').slice(1);
    const mod3Seg = modSegs.find((seg) => seg.includes('<span class="crs-mod-title">Модуль 3</span>'));
    assert(Boolean(mod3Seg), "expected newly materialized module to have data-mod-id");
    const mod3Id = mod3Seg.split('"')[0];
    const mod3TopicSeg = mod3Seg.split('data-topic-drag-id="')[1] || "";
    const mod3TopicId = mod3TopicSeg.split('"')[0];
    assert(Boolean(mod3TopicId), "expected new module to contain default empty topic");
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: mod3TopicId });
    await flushMicrotasks(1);
    const mod3TopicHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      mod3TopicHtml.includes('data-ta-input="topicTitle" value="" placeholder="Название темы"') &&
      mod3TopicHtml.includes('id="cb-ns-title" data-ta-input="nsTitle" value=""') &&
      !mod3TopicHtml.includes("Новый теоретический блок") &&
      !mod3TopicHtml.includes("cb-bullets-list") &&
      !mod3TopicHtml.includes("cb-callout-editor"),
      "expected opening default topic inside newly created module to be completely empty"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-close" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-mod-edit-open", mod: mod3Id });
    await flushMicrotasks(1);
    const modEditHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      modEditHtml.includes("crs-mod-head is-inline-editing") &&
      modEditHtml.includes('id="cb-inline-mod-title"') &&
      modEditHtml.includes('data-ta-input="modTitle" value="" placeholder="Название модуля"') &&
      modEditHtml.includes('data-a="ta-mod-edit-save"') &&
      !modEditHtml.includes("cb-mod-inline-edit") &&
      !modEditHtml.includes("Сохранить модуль"),
      "expected clicking module pencil to open in-place colored header editor with empty value and without duplicate card below"
    );
    globalThis.EGE.views.teacherAgent.onInput("Переименованный модуль", "cb-inline-mod-title", { taInput: "modTitle" });
    clickAction(envTeacherAgent, { a: "ta-mod-edit-save", mod: mod3Id });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("Модуль 3 · Переименованный модуль"),
      "expected saving inline module rename to update module title in syllabus"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: "db-t-join" });
    await flushMicrotasks(1);
    const dbTopicHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbTopicHtml.includes("crs-step-strip") &&
      dbTopicHtml.includes('class="cb-step-pill-edit') &&
      !dbTopicHtml.includes('class="crs-step-num') &&
      dbTopicHtml.includes('data-step-drag-idx="0"') &&
      dbTopicHtml.includes('data-step-grip="0"') &&
      dbTopicHtml.includes('data-tip="Потяните, чтобы переставить"') &&
      dbTopicHtml.includes('data-a="ta-step-kind-menu"') &&
      dbTopicHtml.includes('data-a="ta-topic-step-delete"') &&
      dbTopicHtml.includes('id="cb-lesson-form"') &&
      dbTopicHtml.includes("cb-md-toolbar") &&
      dbTopicHtml.indexOf("cb-md-toolbar") < dbTopicHtml.indexOf('id="cb-ns-title"') &&
      dbTopicHtml.includes('class="cb-notch-field"') &&
      dbTopicHtml.includes('data-cb-tip="Жирный (⌘B)"') &&
      dbTopicHtml.includes('data-cb-tip="Подчёркнутый (⌘U)"') &&
      dbTopicHtml.includes('data-cb-tip="Вставить таблицу"') &&
      !dbTopicHtml.includes('class="cb-md-btn is-b" data-a="ta-md-fmt" data-fmt="bold" data-tip=') &&
      !/class="cb-md-btn[^"]*"[^>]*title="/.test(dbTopicHtml) &&
      dbTopicHtml.includes('class="cb-md-live') &&
      dbTopicHtml.includes('contenteditable="true"') &&
      dbTopicHtml.includes("<b>JOIN</b>") &&
      dbTopicHtml.includes("<code>PRIMARY KEY</code>") &&
      dbTopicHtml.includes('data-fmt="bold"') &&
      dbTopicHtml.includes('data-fmt="italic"') &&
      dbTopicHtml.includes('data-fmt="underline"') &&
      dbTopicHtml.includes('data-fmt="strike"') &&
      dbTopicHtml.includes('data-fmt="table"') &&
      dbTopicHtml.includes('id="cb-md-img-file"') &&
      dbTopicHtml.includes('data-cb-img-upload="1"') &&
      dbTopicHtml.includes('data-cb-tip="Вставить фото"') &&
      dbTopicHtml.includes('id="cb-md-doc-file"') &&
      dbTopicHtml.includes('data-cb-file-upload="1"') &&
      dbTopicHtml.includes('data-pop="heading"') &&
      dbTopicHtml.includes('data-pop-panel="heading"') &&
      dbTopicHtml.includes('data-a="ta-md-heading" data-level="1"') &&
      dbTopicHtml.includes('data-a="ta-md-heading" data-level="6"') &&
      dbTopicHtml.includes('data-a="ta-md-fold-all"') &&
      dbTopicHtml.includes('data-pop="color"') &&
      dbTopicHtml.includes('data-pop="bg"') &&
      dbTopicHtml.includes('data-a="ta-md-color" data-color="red" data-cb-tip="Красный"') &&
      dbTopicHtml.includes('data-a="ta-md-bg" data-bg="yellow"') &&
      !dbTopicHtml.includes("Цвет текста:") &&
      !dbTopicHtml.includes("Маркер:") &&
      !dbTopicHtml.includes("Заголовок:") &&
      !dbTopicHtml.includes("Свернуть:") &&
      !dbTopicHtml.includes(">Красный<") &&
      dbTopicHtml.includes('data-a="ta-ns-callout-toggle"') &&
      !dbTopicHtml.includes("<span>Ключевые пункты</span>") &&
      dbTopicHtml.includes('data-a="ta-ns-video-toggle"') &&
      dbTopicHtml.includes("Запомните сразу") &&
      dbTopicHtml.includes('data-a="ta-topic-step-add-toggle"') &&
      dbTopicHtml.includes('id="cb-step-save-status"') &&
      dbTopicHtml.includes("Сохраняется автоматически ✓") &&
      dbTopicHtml.includes("Сохранить шаг") &&
      !dbTopicHtml.includes("crs-head-stat") &&
      !dbTopicHtml.includes("Шаг 1 из") &&
      !dbTopicHtml.includes("ta-topic-step-move") &&
      !dbTopicHtml.includes("Как увидит ученик") &&
      !dbTopicHtml.includes('id="cb-step-live-preview"'),
      "expected opening Topic №1 in Редактор mode to render digitless pills, Markdown toolbar above notched title/body, and top block buttons"
    );
    clickAction(envTeacherAgent, { a: "ta-ns-video-toggle" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes('id="cb-ns-video"'), "expected top Video toggle button to open video URL field");
    clickAction(envTeacherAgent, { a: "ta-ns-video-toggle" });
    await flushMicrotasks(1);
    assert(!envTeacherAgent.elements.get("main").innerHTML.includes('id="cb-ns-video"'), "expected second Video toggle click to hide video URL field");

    clickAction(envTeacherAgent, { a: "ta-topic-step-add-toggle" });
    await flushMicrotasks(1);
    const addOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      addOpenHtml.includes('class="cb-step-pill-draft-slot"') &&
      addOpenHtml.includes("Новый шаг") &&
      addOpenHtml.includes('class="cb-step-add-bar is-entering"') &&
      !addOpenHtml.includes("Добавить в тему:") &&
      !addOpenHtml.includes("Мини-практика") &&
      !addOpenHtml.includes("Несколько ответов") &&
      !addOpenHtml.includes('data-qtype="multi"') &&
      addOpenHtml.includes("Теория") &&
      addOpenHtml.includes('data-kind="test" data-qtype="single"') &&
      addOpenHtml.includes("Выбор ответа") &&
      addOpenHtml.includes('data-kind="test" data-qtype="input"') &&
      addOpenHtml.includes("Ввод ответа") &&
      addOpenHtml.includes('data-kind="test" data-qtype="match"') &&
      addOpenHtml.includes("Соответствие") &&
      addOpenHtml.includes('data-kind="test" data-qtype="order"') &&
      addOpenHtml.includes("Порядок") &&
      addOpenHtml.includes('data-kind="test" data-qtype="classify"') &&
      addOpenHtml.includes("Распределение") &&
      addOpenHtml.includes('data-kind="test" data-qtype="gaps"') &&
      addOpenHtml.includes("Пропуски в тексте") &&
      addOpenHtml.includes('data-kind="test" data-qtype="punct"') &&
      addOpenHtml.includes("Расстановка знаков") &&
      addOpenHtml.includes("Задача с кодом") &&
      addOpenHtml.includes("Развёрнутый ответ / ДЗ") &&
      addOpenHtml.includes("Отмена"),
      "expected opening + Шаг to show 10 concrete step formats without Добавить в тему, Мини-практика or Несколько ответов"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "theory" });
    await flushMicrotasks(2);
    const addedStepHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      addedStepHtml.includes("cb-step-pill-edit") &&
      addedStepHtml.includes("is-just-added") &&
      !addedStepHtml.includes("cb-step-pill-draft-slot"),
      "expected newly created step pill and editor card to receive is-just-added pop animation"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: "3" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "test", qtype: "single" });
    await flushMicrotasks(2);
    const taChoiceState = globalThis.EGE && globalThis.EGE.views && globalThis.EGE.views.teacherAgent && globalThis.EGE.views.teacherAgent._state;
    const singleEditorHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      singleEditorHtml.includes("отметьте один или несколько верных") &&
      !singleEditorHtml.includes("Формат проверки") &&
      !singleEditorHtml.includes('data-a="ta-quiz-fmt"') &&
      taChoiceState && taChoiceState.newStep.qtype === "single",
      "expected new choice step to start in single mode without duplicate Формат проверки chip row"
    );
    clickAction(envTeacherAgent, { a: "ta-step-opt-toggle", optIdx: "1" });
    await flushMicrotasks(1);
    assert(
      taChoiceState.newStep.qtype === "multi" &&
      Array.isArray(taChoiceState.newStep.correctIndices) &&
      taChoiceState.newStep.correctIndices.length === 2,
      "expected checking 2nd option in Выбор ответа to switch qtype automatically to multi"
    );
    clickAction(envTeacherAgent, { a: "ta-step-opt-toggle", optIdx: "1" });
    await flushMicrotasks(1);
    assert(
      taChoiceState.newStep.qtype === "single" &&
      taChoiceState.newStep.correctIndices.length === 1,
      "expected unchecking 2nd option in Выбор ответа to revert qtype automatically to single"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: "3" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "test", qtype: "match" });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes("Пары соответствия"),
      "expected creating match step directly from add bar to open pairs editor"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: "3" });
    await flushMicrotasks(2);

    // Конструктор «Пропуски в тексте» (gaps): ввод [скобок], авто-банк и предпросмотр
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "test", qtype: "gaps" });
    await flushMicrotasks(2);
    const gapsFormHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      gapsFormHtml.includes('id="cb-ns-gaps-text"') &&
      gapsFormHtml.includes('id="cb-ns-gaps-dist"') &&
      gapsFormHtml.includes('data-a="ta-step-gap-insert"'),
      "expected gaps step constructor fields rendered"
    );
    const taGapsApi = globalThis.EGE && globalThis.EGE.views && globalThis.EGE.views.teacherAgent;
    envTeacherAgent.elements.set("cb-ns-gaps-preview", { id: "cb-ns-gaps-preview", innerHTML: "" });
    taGapsApi.onInput("Утром з[а]рница и прот[и]рали стёкла.", "cb-ns-gaps-text", { taInput: "nsGapsText" });
    taGapsApi.onInput("о, е", "cb-ns-gaps-dist", { taInput: "nsGapsDistractors" });
    assert(
      envTeacherAgent.elements.get("cb-ns-gaps-preview").innerHTML.includes("<b>1)</b> а") &&
      envTeacherAgent.elements.get("cb-ns-gaps-preview").innerHTML.includes("<b>2)</b> и"),
      "expected live gaps preview box to show parsed gaps and bank"
    );
    envTeacherAgent.elements.delete("cb-ns-gaps-preview");
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "preview" });
    await flushMicrotasks(1);
    const gapsPrevHtml = envTeacherAgent.elements.get("main").innerHTML;
    const gapsPk = /data-pkey="([^"]+)"/.exec(gapsPrevHtml);
    assert(gapsPk && gapsPrevHtml.includes("crs-gaps-text") && gapsPrevHtml.includes('data-a="ta-prev-gap-chip"'), "expected authored gaps step in preview mode");
    clickAction(envTeacherAgent, { a: "ta-prev-gap-chip", pkey: gapsPk[1], val: "а" });
    clickAction(envTeacherAgent, { a: "ta-prev-gap-chip", pkey: gapsPk[1], val: "и" });
    clickAction(envTeacherAgent, { a: "ta-prev-check", pkey: gapsPk[1] });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected solving newly created gaps step in preview mode to pass");
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "edit" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: "3" });
    await flushMicrotasks(2);

    // Конструктор «Расстановка знаков» (punct): позиции (1)/(2), отметка запятых и предпросмотр
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "test", qtype: "punct" });
    await flushMicrotasks(2);
    const punctFormHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      punctFormHtml.includes('id="cb-ns-punct-text"') &&
      punctFormHtml.includes('data-a="ta-step-punct-insert"'),
      "expected punct step constructor fields rendered"
    );
    envTeacherAgent.elements.set("cb-ns-punct-digits", { id: "cb-ns-punct-digits", innerHTML: "" });
    taGapsApi.onInput("Как платки (1) так и шкатулки (2) и пряники.", "cb-ns-punct-text", { taInput: "nsPunctText" });
    assert(
      envTeacherAgent.elements.get("cb-ns-punct-digits").innerHTML.includes('data-a="ta-step-punct-toggle" data-num="1"') &&
      envTeacherAgent.elements.get("cb-ns-punct-digits").innerHTML.includes('data-a="ta-step-punct-toggle" data-num="2"'),
      "expected typing (1) and (2) into punct editor to render digit toggle chips"
    );
    envTeacherAgent.elements.delete("cb-ns-punct-digits");
    clickAction(envTeacherAgent, { a: "ta-step-punct-toggle", num: "1" });
    clickAction(envTeacherAgent, { a: "ta-step-punct-toggle", num: "2" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "preview" });
    await flushMicrotasks(1);
    const punctPrevHtml = envTeacherAgent.elements.get("main").innerHTML;
    const punctPk = /data-pkey="([^"]+)"/.exec(punctPrevHtml);
    assert(punctPk && punctPrevHtml.includes("crs-punct-text") && punctPrevHtml.includes('data-a="ta-prev-punct"'), "expected authored punct step in preview mode");
    clickAction(envTeacherAgent, { a: "ta-prev-punct", pkey: punctPk[1], num: "1" });
    clickAction(envTeacherAgent, { a: "ta-prev-punct", pkey: punctPk[1], num: "2" });
    clickAction(envTeacherAgent, { a: "ta-prev-check", pkey: punctPk[1] });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("Верно! Шаг засчитан"), "expected solving newly created punct step in preview mode to pass");
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "edit" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: "3" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-step-pick", idx: "0" });
    await flushMicrotasks(1);
    const taApi = globalThis.EGE && globalThis.EGE.views && globalThis.EGE.views.teacherAgent;
    assert(Boolean(taApi && taApi._state), "expected EGE.views.teacherAgent._state");
    const prevStep0Title = taApi._state.data.courses.find((c) => c.id === "db").templateSteps[0].title;
    taApi.onInput(prevStep0Title + " — авто", "cb-ns-title", { taInput: "nsTitle" });
    assert(
      taApi._state.data.courses.find((c) => c.id === "db").templateSteps[0].title === prevStep0Title + " — авто",
      "expected onInput on nsTitle to sync immediately into course.templateSteps without clicking Сохранить шаг"
    );
    taApi.onInput(prevStep0Title, "cb-ns-title", { taInput: "nsTitle" });
    clickAction(envTeacherAgent, { a: "ta-ns-bullets-toggle" });
    await flushMicrotasks(1);
    assert(!envTeacherAgent.elements.get("main").innerHTML.includes("cb-bullets-list"), "expected top Key Points toggle to hide bullets list");
    clickAction(envTeacherAgent, { a: "ta-ns-bullets-toggle" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("cb-bullets-list"), "expected top Key Points toggle to restore bullets list");
    clickAction(envTeacherAgent, { a: "ta-ns-callout-toggle" });
    await flushMicrotasks(1);
    assert(!envTeacherAgent.elements.get("main").innerHTML.includes("cb-callout-editor"), "expected top Remember Callout toggle to hide callout editor");
    clickAction(envTeacherAgent, { a: "ta-ns-callout-toggle" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("cb-callout-editor"), "expected top Remember Callout toggle to restore callout editor");

    const utilsRich = globalThis.EGE && globalThis.EGE.utils && globalThis.EGE.utils.rich;
    const utilsRichBlocks = globalThis.EGE && globalThis.EGE.utils && globalThis.EGE.utils.richBlocks;
    assert(typeof utilsRich === "function" && typeof utilsRichBlocks === "function", "expected EGE.utils.rich and EGE.utils.richBlocks");
    const richOut = utilsRich("**b** *i* ++u++ ~~s~~ {c:blue}clr{/c} {bg:yellow}hi{/bg} COUNT(*)");
    assert(
      richOut.includes("<b>b</b>") &&
      richOut.includes("<i>i</i>") &&
      richOut.includes("<u>u</u>") &&
      richOut.includes("<s>s</s>") &&
      richOut.includes('class="md-c md-c-blue"') &&
      richOut.includes('class="md-bg md-bg-yellow"') &&
      richOut.includes("COUNT(*)"),
      "expected rich Markdown formatting to render bold/italic/underline/strike/color/bg without breaking COUNT(*)"
    );
    const tblOut = utilsRichBlocks("| A | B |\n| --- | --- |\n| 1 | 2 |");
    assert(tblOut.includes('<table class="qtbl">') && tblOut.includes("<th>A</th>") && tblOut.includes("<td>2</td>"), "expected richBlocks to render Markdown table");
    const blankOut = utilsRichBlocks("ыфв\n\n\n\n\nфыв");
    assert(
      (blankOut.match(/class="crs-md-spacer"/g) || []).length === 3 &&
      blankOut.includes("ыфв") &&
      blankOut.includes("фыв"),
      "expected richBlocks to preserve consecutive blank lines as crs-md-spacer elements"
    );
    assert(utilsRich("ыфв    фыв") === "ыфв &nbsp;&nbsp;&nbsp;фыв", "expected rich to preserve multiple spaces cleanly");
    const obsHtml = globalThis.EGE._ta.markdownToEditableHTML("### **Этап D (`tutor-schedule.js`)**\n\n\nТекст", false);
    assert(
      obsHtml.includes('class="cb-md-line is-h3"') &&
      obsHtml.includes('class="cb-md-fold-btn"') &&
      obsHtml.includes('data-a="ta-md-fold-toggle"') &&
      obsHtml.includes('<span class="cb-md-tok cb-md-tok-block">### </span>') &&
      obsHtml.includes('<span class="cb-md-tok">**</span>') &&
      obsHtml.includes('<span class="cb-md-tok">`</span><code>tutor-schedule.js</code>') &&
      (obsHtml.match(/<div class="cb-md-line"><br><\/div>/g) || []).length === 2 &&
      obsHtml.includes("Текст"),
      "expected Obsidian live editor HTML to wrap tokens for active-line reveal, preserve blank lines, and render heading fold button"
    );
    const obsH6Html = globalThis.EGE._ta.markdownToEditableHTML("# Заг1\n###### Заг6", false);
    assert(
      obsH6Html.includes('class="cb-md-line is-h1"') &&
      obsH6Html.includes('class="cb-md-line is-h6"'),
      "expected Obsidian live editor HTML to support H1..H6 levels"
    );
    const makeFoldNode = (classes, ds) => {
      const set = new Set(classes);
      const node = {
        dataset: Object.assign({}, ds || {}),
        children: [],
        parentNode: null,
        classList: {
          contains: (c) => set.has(c),
          add: (c) => set.add(c),
          remove: (c) => set.delete(c),
          toggle: (c, force) => (force === undefined ? (set.has(c) ? (set.delete(c), false) : (set.add(c), true)) : (force ? (set.add(c), true) : (set.delete(c), false)))
        },
        attrs: {},
        setAttribute(k, v) { this.attrs[k] = String(v); },
        closest(sel) {
          if (sel === ".cb-md-line" && set.has("cb-md-line")) return node;
          if (sel === ".crs-md-h[data-md-h-lvl]" && set.has("crs-md-h") && node.dataset.mdHLvl) return node;
          if (sel === "[data-ta-md-live]" && node.dataset.taMdLive) return node;
          return node.parentNode ? node.parentNode.closest(sel) : null;
        },
        querySelector() { return node._btn || null; }
      };
      return node;
    };
    const liveRoot = makeFoldNode(["cb-md-live"], { taMdLive: "nsBody" });
    const lH1a = makeFoldNode(["cb-md-line", "is-h1"]);
    lH1a._btn = makeFoldNode(["cb-md-fold-btn"]);
    lH1a._btn.parentNode = lH1a;
    const lH2 = makeFoldNode(["cb-md-line", "is-h2"]);
    lH2._btn = makeFoldNode(["cb-md-fold-btn"]);
    lH2._btn.parentNode = lH2;
    const lH3 = makeFoldNode(["cb-md-line", "is-h3"]);
    const lP1 = makeFoldNode(["cb-md-line"]);
    const lH2b = makeFoldNode(["cb-md-line", "is-h2"]);
    const lP2 = makeFoldNode(["cb-md-line"]);
    const lH1b = makeFoldNode(["cb-md-line", "is-h1"]);
    [lH1a, lH2, lH3, lP1, lH2b, lP2, lH1b].forEach((n) => {
      n.parentNode = liveRoot;
      liveRoot.children.push(n);
    });
    globalThis.EGE._ta.toggleObsidianHeadingFold(lH2._btn);
    assert(
      lH2.classList.contains("is-folded") &&
      lH2._btn.attrs["aria-expanded"] === "false" &&
      lH3.classList.contains("is-folded-hidden") &&
      lP1.classList.contains("is-folded-hidden") &&
      !lH2b.classList.contains("is-folded-hidden") &&
      !lP2.classList.contains("is-folded-hidden"),
      "expected folding H2 to hide nested H3 and body until next H2"
    );
    globalThis.EGE._ta.toggleObsidianHeadingFold(lH1a._btn);
    assert(
      lH1a.classList.contains("is-folded") &&
      lH2.classList.contains("is-folded-hidden") &&
      lH2b.classList.contains("is-folded-hidden") &&
      lP2.classList.contains("is-folded-hidden") &&
      !lH1b.classList.contains("is-folded-hidden"),
      "expected folding H1 to hide all subheadings until next H1"
    );
    globalThis.EGE._ta.toggleObsidianHeadingFold(lH1a._btn);
    assert(
      !lH2.classList.contains("is-folded-hidden") &&
      lH2.classList.contains("is-folded") &&
      lH3.classList.contains("is-folded-hidden") &&
      !lH2b.classList.contains("is-folded-hidden"),
      "expected unfolding H1 to keep previously folded H2 collapsed"
    );
    const renderedHHtml = utilsRichBlocks("# Заг 1\n###### Заг 6\nТекст");
    assert(
      renderedHHtml.includes('class="crs-md-h is-h1" data-md-h-lvl="1"') &&
      renderedHHtml.includes('class="crs-md-h is-h6" data-md-h-lvl="6"') &&
      renderedHHtml.includes('class="crs-md-fold-btn" data-md-fold-rendered="1"'),
      "expected EGE.utils.richBlocks to render H1..H6 with Obsidian fold buttons"
    );
    const renRoot = makeFoldNode(["crs-md-wrap"]);
    const rH1 = makeFoldNode(["crs-md-h", "is-h1"], { mdHLvl: "1" });
    rH1._btn = makeFoldNode(["crs-md-fold-btn"]);
    rH1._btn.parentNode = rH1;
    const rP = makeFoldNode(["crs-p"]);
    const rH1b = makeFoldNode(["crs-md-h", "is-h1"], { mdHLvl: "1" });
    [rH1, rP, rH1b].forEach((n) => {
      n.parentNode = renRoot;
      renRoot.children.push(n);
    });
    globalThis.EGE.utils.toggleRenderedHeadingFold(rH1._btn);
    assert(
      rH1.classList.contains("is-folded") &&
      rP.classList.contains("is-folded-hidden") &&
      !rH1b.classList.contains("is-folded-hidden"),
      "expected EGE.utils.toggleRenderedHeadingFold to collapse section until next same/higher heading"
    );
    const imgMd = "![Схема|360](/api/teacher-agent/media/img-0123456789abcd.png)\nТекст";
    const obsImgHtml = globalThis.EGE._ta.markdownToEditableHTML(imgMd, false);
    assert(
      obsImgHtml.includes('class="cb-live-img-wrap"') &&
      obsImgHtml.includes('data-img-width="360"') &&
      obsImgHtml.includes('style="width:360px"') &&
      obsImgHtml.includes('data-img-resize="right"') &&
      obsImgHtml.includes('data-a="ta-img-size"') &&
      obsImgHtml.includes('data-a="ta-img-del"'),
      "expected markdownToEditableHTML to render live resizable photo block with width=360"
    );
    const imgFigNode = {
      nodeType: 1,
      tagName: "FIGURE",
      dataset: {
        imgSrc: "/api/teacher-agent/media/img-0123456789abcd.png",
        imgAlt: "Схема",
        imgWidth: "360"
      },
      classList: { contains: (c) => c === "cb-live-img-wrap" },
      getAttribute(attr) {
        if (attr === "contenteditable") return "false";
        return null;
      }
    };
    const serializedImgMd = globalThis.EGE._ta.domToMarkdown({ childNodes: [imgFigNode] }, false);
    assert(
      serializedImgMd === "![Схема|360](/api/teacher-agent/media/img-0123456789abcd.png)",
      "expected domToMarkdown to serialize .cb-live-img-wrap back to ![alt|width](url)"
    );
    const renderedImgHtml = utilsRichBlocks("![Схема|360](/api/teacher-agent/media/img-0123456789abcd.png)");
    assert(
      renderedImgHtml.includes('<figure class="crs-md-fig" style="width:360px;max-width:100%"><img class="crs-md-img"'),
      "expected EGE.utils.richBlocks to render <figure class='crs-md-fig'> with custom width"
    );
    const imgSpecCenter = globalThis.EGE.utils.parseMdImageAltSpec("Схема|360|center");
    const imgSpecRight = globalThis.EGE.utils.parseMdImageAltSpec("Схема|right");
    assert(
      imgSpecCenter.alt === "Схема" && imgSpecCenter.width === 360 && imgSpecCenter.align === "center" &&
      imgSpecRight.alt === "Схема" && imgSpecRight.width === 0 && imgSpecRight.align === "right",
      "expected parseMdImageAltSpec to extract optional width and left/center/right align"
    );
    const obsImgCenterHtml = globalThis.EGE._ta.markdownToEditableHTML("![Схема|360|center](/api/teacher-agent/media/img-0123456789abcd.png)", false);
    assert(
      obsImgCenterHtml.includes("is-align-center") &&
      obsImgCenterHtml.includes('data-img-align="center"') &&
      obsImgCenterHtml.includes('data-a="ta-img-align" data-align="left"') &&
      obsImgCenterHtml.includes('data-a="ta-img-align" data-align="center"') &&
      obsImgCenterHtml.includes('data-a="ta-img-align" data-align="right"'),
      "expected markdownToEditableHTML to render align controls and is-align-center class"
    );
    const renderedRightImgHtml = utilsRichBlocks("![Схема|360|right](/api/teacher-agent/media/img-0123456789abcd.png)");
    assert(
      renderedRightImgHtml.includes('<figure class="crs-md-fig is-align-right" style="width:360px;max-width:100%">'),
      "expected richBlocks to apply is-align-right class on aligned image figures"
    );
    const fileMd = "[file:Методичка.docx|245 КБ](/api/teacher-agent/files/doc-0123456789abcd.docx)";
    const obsFileHtml = globalThis.EGE._ta.markdownToEditableHTML(fileMd, false);
    assert(
      obsFileHtml.includes('class="cb-live-file-wrap"') &&
      obsFileHtml.includes("DOCX") &&
      obsFileHtml.includes("Методичка.docx") &&
      obsFileHtml.includes('data-a="ta-file-del"'),
      "expected markdownToEditableHTML to render .cb-live-file-wrap card for [file:...](url)"
    );
    const fileCardNode = {
      nodeType: 1,
      tagName: "DIV",
      dataset: {
        fileUrl: "/api/teacher-agent/files/doc-0123456789abcd.docx",
        fileName: "Методичка.docx",
        fileSize: "245 КБ"
      },
      classList: { contains: (c) => c === "cb-live-file-wrap" },
      getAttribute(attr) {
        if (attr === "contenteditable") return "false";
        return null;
      }
    };
    const serializedFileMd = globalThis.EGE._ta.domToMarkdown({ childNodes: [fileCardNode] }, false);
    assert(
      serializedFileMd === fileMd,
      "expected domToMarkdown to serialize .cb-live-file-wrap back to [file:name|size](url)"
    );
    const renderedPdfHtml = utilsRichBlocks("[file:Методичка.pdf|1.2 МБ](/api/teacher-agent/files/doc-0123456789abcd.pdf)");
    assert(
      renderedPdfHtml.includes('class="crs-md-file"') &&
      renderedPdfHtml.includes("PDF") &&
      renderedPdfHtml.includes("Методичка.pdf"),
      "expected EGE.utils.richBlocks to render .crs-md-file attachment card"
    );
    const prevBodyDraft = taApi._state.newStep.body;
    taApi._state.newStep.body = "Строка 1\n\n\n\nСтрока 2   пробелы";
    const builtPayload = globalThis.EGE._ta.buildStepPayloadFromEditor();
    assert(
      builtPayload.blocks[0].text === "Строка 1\n\n\n\nСтрока 2   пробелы" &&
      builtPayload.contentMd === "Строка 1\n\n\n\nСтрока 2   пробелы",
      "expected buildStepPayloadFromEditor to preserve consecutive blank lines and multi-spaces"
    );
    taApi._state.newStep.body = prevBodyDraft;
    clickAction(envTeacherAgent, { a: "ta-md-source-toggle" });
    await flushMicrotasks(1);
    const mdRawHtml = envTeacherAgent.elements.get("main").innerHTML;
    const rowsMatch = mdRawHtml.match(/id="cb-ns-body"[^>]*\brows="(\d+)"/);
    assert(
      mdRawHtml.includes('<textarea class="cb-notch-textarea" id="cb-ns-body" data-ta-input="nsBody" data-autogrow="1"') &&
      rowsMatch &&
      Number(rowsMatch[1]) >= 10,
      "expected MD source toggle to switch editor fields to full-size auto-growing raw Markdown textarea (rows >= 10)"
    );
    clickAction(envTeacherAgent, { a: "ta-md-source-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('id="cb-ns-body" contenteditable="true"'),
      "expected second MD toggle click to restore Obsidian live editor"
    );

    assert(
      globalThis.EGE.utils.detectCodeLang('print("hello world!")', "") === "python" &&
      globalThis.EGE.utils.detectCodeLang("SELECT id FROM users;", "") === "sql" &&
      globalThis.EGE.utils.detectCodeLang("const x = () => 1;", "") === "javascript",
      "expected EGE.utils.detectCodeLang to auto-detect python/sql/javascript"
    );
    const hlPy = globalThis.EGE.utils.highlightCodeHTML('# cmt\ndef f(x):\n  return "ok" + str(42)', "python");
    assert(
      hlPy.includes('class="hl-cm"') &&
      hlPy.includes('class="hl-kw"') &&
      hlPy.includes('class="hl-fn"') &&
      hlPy.includes('class="hl-str"') &&
      hlPy.includes('class="hl-num"'),
      "expected highlightCodeHTML to emit comment/keyword/function/string/number token spans"
    );
    const renderedCodeHtml = utilsRichBlocks('```\nprint("hello world!")\n```');
    assert(
      renderedCodeHtml.includes('class="cb-md-codeblock"') &&
      renderedCodeHtml.includes('data-code-lang="python"') &&
      renderedCodeHtml.includes('>Python<') &&
      renderedCodeHtml.includes('data-md-code-copy="1"') &&
      renderedCodeHtml.includes('class="hl-fn"') &&
      renderedCodeHtml.includes('class="hl-str"'),
      "expected richBlocks to render code card with auto-detected language, syntax highlighting, and Copy button"
    );
    const obsCodeHtml = globalThis.EGE._ta.markdownToEditableHTML('```\nprint("hello world!")\n```', false);
    assert(
      obsCodeHtml.includes('class="cb-live-code-wrap"') &&
      obsCodeHtml.includes('data-live-code="1"') &&
      obsCodeHtml.includes('data-cb-code-lang="1"') &&
      obsCodeHtml.includes('data-cb-code-ta="1"') &&
      obsCodeHtml.includes("Авто (Python)") &&
      obsCodeHtml.includes('data-a="ta-md-code-copy"') &&
      obsCodeHtml.includes('data-a="ta-md-code-del"') &&
      obsCodeHtml.includes('class="hl-fn"') &&
      obsCodeHtml.includes('class="hl-str"'),
      "expected markdownToEditableHTML to render interactive cb-live-code-wrap card with language picker, copy/delete buttons, and syntax highlighting"
    );
    const codeCardNode = {
      nodeType: 1,
      tagName: "DIV",
      dataset: {
        codeLang: "python",
        codeText: 'print("hello world!")'
      },
      classList: { contains: (c) => c === "cb-live-code-wrap" },
      getAttribute(attr) {
        if (attr === "contenteditable") return "false";
        return null;
      }
    };
    const serializedCodeMd = globalThis.EGE._ta.domToMarkdown({ childNodes: [codeCardNode] }, false);
    assert(
      serializedCodeMd === '```python\nprint("hello world!")\n```',
      "expected domToMarkdown to serialize .cb-live-code-wrap back to fenced markdown"
    );

    clickAction(envTeacherAgent, { a: "ta-step-kind-menu", idx: "0" });
    await flushMicrotasks(1);
    const dbKindMenuHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbKindMenuHtml.includes("cb-step-kind-bar") &&
      !dbKindMenuHtml.includes("Тип шага 1:") &&
      !dbKindMenuHtml.includes("Мини-практика") &&
      !dbKindMenuHtml.includes("Несколько ответов") &&
      !dbKindMenuHtml.includes('data-qtype="multi"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="theory"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="single"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="input"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="match"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="order"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="classify"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="gaps"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="test" data-qtype="punct"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="code"') &&
      dbKindMenuHtml.includes('data-a="ta-step-kind-pick" data-kind="homework"'),
      "expected clicking pencil on step pill to open 10-format selector bar below strip without Мини-практика or Несколько ответов"
    );
    clickAction(envTeacherAgent, { a: "ta-step-kind-menu", idx: "0" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-step-reorder", from: "0", to: "1" });
    await flushMicrotasks(2);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('data-idx="1" aria-selected="true"'),
      "expected drag-reorder to move step 0 to index 1"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-reorder", from: "1", to: "0" });
    await flushMicrotasks(2);
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "preview" });
    await flushMicrotasks(1);
    const dbPreviewTheoryHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbPreviewTheoryHtml.includes("crs-callout") &&
      dbPreviewTheoryHtml.includes("Запомните сразу") &&
      dbPreviewTheoryHtml.includes("Понятно, дальше к практике") &&
      !dbPreviewTheoryHtml.includes("crs-badge") &&
      !dbPreviewTheoryHtml.includes("Теория · Блок 1") &&
      !dbPreviewTheoryHtml.includes("crs-step-num") &&
      !dbPreviewTheoryHtml.includes("cb-step-drag-grip") &&
      !dbPreviewTheoryHtml.includes("cb-step-mini-btn") &&
      !dbPreviewTheoryHtml.includes('data-a="ta-topic-drawer-toggle"'),
      "expected Глазами ученика toggle to render Theory card with clean digitless student pills"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-pick", idx: "1" });
    await flushMicrotasks(1);
    const dbQuizHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbQuizHtml.includes('class="opts"') &&
      dbQuizHtml.includes('class="opt"') &&
      dbQuizHtml.includes("Проверить ответ") &&
      dbQuizHtml.includes("crs-step-pill is-theory is-done") &&
      dbQuizHtml.includes("cb-step-done-badge") &&
      dbQuizHtml.includes("просмотрено"),
      "expected step 2 in Глазами ученика mode to display interactive Test card and mark viewed step 1 square tile as done"
    );
    clickAction(envTeacherAgent, { a: "ta-prev-pick", pkey: "__live__", idx: "1" });
    clickAction(envTeacherAgent, { a: "ta-prev-check", pkey: "__live__" });
    await flushMicrotasks(1);
    const dbQuizDoneHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbQuizDoneHtml.includes('class="feedback" data-r="2"') &&
      dbQuizDoneHtml.includes("Верно! Шаг засчитан") &&
      dbQuizDoneHtml.includes("is-cur is-done") &&
      dbQuizDoneHtml.includes("выполнено"),
      "expected interactive Test check in Глазами ученика mode to render student feedback banner and mark solved tile as done"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-pick", idx: "0" });
    await flushMicrotasks(1);
    const dbRevisitTheoryHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbRevisitTheoryHtml.includes("Просмотрено") &&
      dbRevisitTheoryHtml.includes("is-theory is-cur is-done"),
      "expected revisiting already-viewed theory step to keep done state on both square tile and card header"
    );
    const savedTopicIdForReset = taApi._state.courseTopicId;
    clickAction(envTeacherAgent, { a: "ta-topic-close" });
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);
    const dbCourseProgHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      dbCourseProgHtml.includes('data-a="ta-preview-progress-reset"') &&
      !dbCourseProgHtml.includes(">0/" + taApi._state.data.courses.find((c) => c.id === taApi._state.courseOpenId).templateSteps.length + " шагов"),
      "expected course-level Student Preview to display non-zero step progress and reset button"
    );
    clickAction(envTeacherAgent, { a: "ta-preview-progress-reset" });
    await flushMicrotasks(1);
    const dbCourseProgResetHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !dbCourseProgResetHtml.includes('data-a="ta-preview-progress-reset"') &&
      dbCourseProgResetHtml.includes(">0/" + taApi._state.data.courses.find((c) => c.id === taApi._state.courseOpenId).templateSteps.length + " шагов"),
      "expected resetting preview progress to clear counters back to 0"
    );
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: savedTopicIdForReset });
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "edit" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-quiz-fmt", qtype: "match" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes('data-ta-input="nsPairL"'), "expected match constructor pair inputs");
    clickAction(envTeacherAgent, { a: "ta-quiz-fmt", qtype: "order" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes('data-ta-input="nsOrderItem"'), "expected order constructor sequence inputs");
    clickAction(envTeacherAgent, { a: "ta-quiz-fmt", qtype: "classify" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes('data-ta-input="nsClassifyText"'), "expected classify constructor statement inputs");

    // Шаг «Код»: IDE-редактор, эталон, разбор, дублирование тестов и предпросмотр ученика
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "code" });
    await flushMicrotasks(2);
    const codeEditorHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      codeEditorHtml.includes('class="cb-code-ide"') &&
      codeEditorHtml.includes('class="cb-code-gutter') &&
      codeEditorHtml.includes('data-code-ide="starter"') &&
      codeEditorHtml.includes('data-a="ta-step-lang-pick" data-lang="cpp"') &&
      codeEditorHtml.includes('class="cb-tc-card"') &&
      codeEditorHtml.includes('class="cb-tc-area" data-ta-input="nsTestIn"') &&
      codeEditorHtml.includes('data-a="ta-ns-solution-toggle"') &&
      codeEditorHtml.includes('data-a="ta-ns-explain-toggle"'),
      "expected upgraded code step editor with IDE frame, 5 languages including C++, test card textareas, and solution/explain toggles"
    );
    clickAction(envTeacherAgent, { a: "ta-code-insert-tpl", target: "starter" });
    await flushMicrotasks(1);
    assert(
      taApi._state.newStep.starterCode.includes("int(input())") &&
      taApi._state.newStep.tests[0].stdin === "5" &&
      taApi._state.newStep.tests[0].expected === "5",
      "expected ta-code-insert-tpl to insert Python starter template and sample test case"
    );
    clickAction(envTeacherAgent, { a: "ta-ns-solution-toggle" });
    clickAction(envTeacherAgent, { a: "ta-ns-explain-toggle" });
    await flushMicrotasks(1);
    const codeFullHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      codeFullHtml.includes('id="cb-ns-solution"') &&
      codeFullHtml.includes('id="cb-ns-explain"') &&
      codeFullHtml.includes('data-a="ta-code-copy-starter"'),
      "expected toggling solution and explain to render cb-ns-solution IDE and cb-ns-explain field"
    );
    clickAction(envTeacherAgent, { a: "ta-code-copy-starter" });
    clickAction(envTeacherAgent, { a: "ta-step-test-dup", testIdx: "0" });
    await flushMicrotasks(1);
    assert(
      taApi._state.newStep.solutionCode === taApi._state.newStep.starterCode &&
      (envTeacherAgent.elements.get("main").innerHTML.match(/class="cb-tc-card"/g) || []).length === 2,
      "expected copying starter into solution and duplicating test card to create 2 test cards"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "preview" });
    await flushMicrotasks(1);
    const codePreviewHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      codePreviewHtml.includes('data-code-ide="preview"') &&
      codePreviewHtml.includes('data-a="ta-prev-code-run"') &&
      codePreviewHtml.includes('data-a="ta-prev-code-fill-sol"') &&
      codePreviewHtml.includes('data-a="ta-prev-code-reset"') &&
      codePreviewHtml.includes('crs-code-examples'),
      "expected Глазами ученика code step to render interactive IDE, fill-solution/reset/run controls, and examples table"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "edit" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: String(taApi._state.courseStepIdx) });
    await flushMicrotasks(2);

    assert(
      globalThis.EGE._ta.normalizeDeadlineDateIso("2026-12-10") === "2026-12-10" &&
      globalThis.EGE._ta.normalizeDeadlineDateIso("10.12.2026 18:00") === "2026-12-10" &&
      globalThis.EGE._ta.normalizeDeadlineDateIso("abc") === "" &&
      globalThis.EGE._ta.formatDeadlineDateRu("2026-12-10") === "10.12.2026",
      "expected deadline helpers to normalize ISO/RU dates passively and format DD.MM.YYYY"
    );
    const fullPresetHw = (globalThis.EGE._ta.buildPresetSteps("intensive", "Тест") || []).find((s) => s.kind === "homework");
    assert(
      fullPresetHw && fullPresetHw.deliverableFormat === "" &&
      globalThis.EGE._ta.isDeliverableChipActive(fullPresetHw.deliverableFormat, "Любой формат"),
      "expected preset homework step to default to empty (any) deliverableFormat"
    );
    assert(
      globalThis.EGE._ta.normalizeDeliverableToken("Файл") === "Любой файл" &&
      globalThis.EGE._ta.isDeliverableChipActive("Файл", "Любой файл") &&
      globalThis.EGE._ta.toggleDeliverableFormat("", "Любой файл") === "Любой файл" &&
      globalThis.EGE._ta.toggleDeliverableFormat("Любой файл", "Исходный код") === "Любой файл, Исходный код" &&
      globalThis.EGE._ta.toggleDeliverableFormat("Файл, Исходный код", "Любой файл") === "Исходный код" &&
      globalThis.EGE._ta.toggleDeliverableFormat("Исходный код", "Исходный код") === "" &&
      globalThis.EGE._ta.toggleDeliverableFormat("Фото тетради", "Любой файл") === "Фото тетради, Любой файл" &&
      globalThis.EGE._ta.toggleDeliverableFormat("Любой файл, Исходный код", "Любой формат") === "",
      "expected toggleDeliverableFormat to support Любой файл, legacy Файл compatibility, multi-select, custom text preservation, and reset"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-create", kind: "homework" });
    await flushMicrotasks(2);
    const hwEditorHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !hwEditorHtml.includes("Формат сдачи") &&
      !hwEditorHtml.includes('data-a="ta-ns-deliv-pick"') &&
      !hwEditorHtml.includes('id="cb-ns-deliverable"') &&
      !hwEditorHtml.includes("Исходный код") &&
      !hwEditorHtml.includes("Ссылка / презентация") &&
      !hwEditorHtml.includes("Текстовый ответ") &&
      hwEditorHtml.includes('data-cb-hw-editor-drop="1"') &&
      hwEditorHtml.includes('data-cb-ns-hw-upload="1"') &&
      !/data-cb-ns-hw-upload="1"[^>]*accept=/i.test(hwEditorHtml) &&
      hwEditorHtml.includes("Любой файл до 5 ГБ") &&
      hwEditorHtml.includes('id="cb-ns-check-mode"') &&
      hwEditorHtml.includes('data-a="ta-ns-hw-check-toggle"') &&
      hwEditorHtml.includes("Ручная проверка") &&
      hwEditorHtml.includes('<input type="date" class="cb-notch-input cb-notch-date" id="cb-ns-deadline" data-ta-input="nsDeadline"'),
      "expected homework editor to replace format chips with 5 GB any-file dropzone, single manual/auto toggle button, and deadline picker"
    );
    globalThis.EGE.views.teacherAgent.onInput("2026-12-10", "cb-ns-deadline", { taInput: "nsDeadline" });
    assert(
      taApi._state.newStep.deadline === "2026-12-10",
      "expected nsDeadline onInput to store normalized ISO date"
    );
    const origFdEdHw = globalThis.FormData;
    globalThis.FormData = MockFormData;
    const prevFetchEdHw = globalThis.fetch;
    globalThis.fetch = async (url, opts) => {
      if (String(url || "").includes("/api/teacher-agent/files?scope=homework")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            url: "/api/teacher-agent/files/doc-ed1234567890abcd.zip",
            originalName: "dataset_5gb_ready.zip",
            sizeBytes: 4096
          })
        };
      }
      return prevFetchEdHw ? prevFetchEdHw(url, opts) : { ok: false, status: 404, json: async () => ({}) };
    };
    try {
      await globalThis.EGE._ta.handleEditorHomeworkFilesPick([{ name: "dataset_5gb_ready.zip", size: 4096 }]);
      await flushMicrotasks(2);
      assert(
        Array.isArray(taApi._state.newStep.hwFiles) &&
        taApi._state.newStep.hwFiles.length === 1 &&
        envTeacherAgent.elements.get("main").innerHTML.includes("dataset_5gb_ready.zip"),
        "expected editor 5 GB upload to attach file chip to homework step"
      );
      clickAction(envTeacherAgent, { a: "ta-ns-hw-file-del", idx: "0" });
      await flushMicrotasks(1);
      assert(
        taApi._state.newStep.hwFiles.length === 0 &&
        !envTeacherAgent.elements.get("main").innerHTML.includes("dataset_5gb_ready.zip"),
        "expected ta-ns-hw-file-del to remove attached homework file"
      );
    } finally {
      globalThis.FormData = origFdEdHw;
      globalThis.fetch = prevFetchEdHw;
    }
    clickAction(envTeacherAgent, { a: "ta-ns-hw-check-toggle" });
    await flushMicrotasks(1);
    assert(
      taApi._state.newStep.checkMode === "auto" &&
      envTeacherAgent.elements.get("main").innerHTML.includes("Автопроверка задания"),
      "expected ta-ns-hw-check-toggle to switch between Ручная проверка and Автопроверка задания"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "preview" });
    await flushMicrotasks(1);
    const hwPreviewHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      !hwPreviewHtml.includes("Формат сдачи:") &&
      hwPreviewHtml.includes("Автопроверка задания") &&
      hwPreviewHtml.includes("Срок: 10.12.2026") &&
      hwPreviewHtml.includes('class="cb-hw-title-row"') &&
      hwPreviewHtml.includes('data-cb-prev-hw-drop="1"') &&
      hwPreviewHtml.includes('data-a="ta-prev-hw-file-pick"') &&
      hwPreviewHtml.includes('data-cb-prev-hw-upload="1"') &&
      hwPreviewHtml.includes("Добавить файл") &&
      hwPreviewHtml.includes("Любой файл до 5 ГБ") &&
      !/data-cb-prev-hw-upload="1"[^>]*accept=/i.test(hwPreviewHtml) &&
      !hwPreviewHtml.includes("<span></span>"),
      "expected preview homework card to show check mode badge, 5 GB dropzone without accept filter, and aligned title+deadline row"
    );
    const hwPrevKeyMatch = hwPreviewHtml.match(/data-pkey="([^"]+)"/);
    assert(hwPrevKeyMatch && hwPrevKeyMatch[1], "expected preview homework pkey attribute");
    const hwPrevKey = hwPrevKeyMatch[1];
    const origFdPrevHw = globalThis.FormData;
    globalThis.FormData = MockFormData;
    const prevFetchPrevHw = globalThis.fetch;
    globalThis.fetch = async (url, opts) => {
      if (String(url || "").includes("/api/teacher-agent/files?scope=homework")) {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            url: "/api/teacher-agent/files/doc-1234567890abcdef.csv",
            originalName: "preview_report.csv",
            sizeBytes: 1536
          })
        };
      }
      return prevFetchPrevHw ? prevFetchPrevHw(url, opts) : { ok: false, status: 404, json: async () => ({}) };
    };
    try {
      await globalThis.EGE._ta.handlePreviewHomeworkFilesPick(hwPrevKey, [{ name: "preview_report.csv", size: 1536 }]);
      await flushMicrotasks(2);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("preview_report.csv") &&
        envTeacherAgent.elements.get("main").innerHTML.includes('data-a="ta-prev-hw-file-del"'),
        "expected Глазами ученика preview upload to show attached file chip"
      );
      clickAction(envTeacherAgent, { a: "ta-prev-hw-done", pkey: hwPrevKey });
      await flushMicrotasks(1);
      clickAction(envTeacherAgent, { a: "ta-prev-hw-file-del", pkey: hwPrevKey, idx: "0" });
      await flushMicrotasks(1);
      assert(
        !envTeacherAgent.elements.get("main").innerHTML.includes("preview_report.csv"),
        "expected ta-prev-hw-file-del to remove attached preview file"
      );
    } finally {
      globalThis.FormData = origFdPrevHw;
      globalThis.fetch = prevFetchPrevHw;
    }
    clickAction(envTeacherAgent, { a: "ta-topic-mode", mode: "edit" });
    await flushMicrotasks(1);
    clickAction(envTeacherAgent, { a: "ta-ns-deadline-clear" });
    await flushMicrotasks(1);
    assert(
      taApi._state.newStep.deadline === "",
      "expected ta-ns-deadline-clear to clear homework deadline date"
    );
    clickAction(envTeacherAgent, { a: "ta-topic-step-delete", idx: String(taApi._state.courseStepIdx) });
    await flushMicrotasks(2);

    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    await flushMicrotasks(1);
    assert(envTeacherAgent.elements.get("main").innerHTML.includes("← Вернуться в редактор"), "expected student preview mode");
    clickAction(envTeacherAgent, { a: "ta-course-student-preview" });
    clickAction(envTeacherAgent, { a: "ta-topic-close" });
    clickAction(envTeacherAgent, { a: "ta-course-detail-tab", tab: "materials" });
    await flushMicrotasks(1);
    const matClosedHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      matClosedHtml.includes("cb-mat-panel") &&
      matClosedHtml.includes("5 ГБ") &&
      globalThis.EGE._ta.formatFileSizeRu(5 * 1024 * 1024 * 1024) === "5 ГБ",
      "expected compact Materials tab with 5 GB hint and GB formatter"
    );
    clickAction(envTeacherAgent, { a: "ta-mat-form-toggle" });
    await flushMicrotasks(1);
    const matOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      matOpenHtml.includes('class="cb-mat-form"') &&
      matOpenHtml.includes('<fieldset class="stu-notch-field">') &&
      matOpenHtml.includes('id="cb-nm-title"') &&
      matOpenHtml.includes('id="cb-nm-content"') &&
      matOpenHtml.includes('data-cb-mat-file-upload="1"') &&
      matOpenHtml.includes("Добавить файл") &&
      matOpenHtml.includes("Любой файл до 5 ГБ") &&
      !matOpenHtml.includes('id="cb-nm-sec"') &&
      !matOpenHtml.includes('id="cb-nm-fmt"') &&
      !matOpenHtml.includes(">Раздел<") &&
      !matOpenHtml.includes(">Формат<") &&
      !matOpenHtml.includes(">Закрыть<"),
      "expected compact add-material form with notched fields for title/description and Добавить файл (no Раздел/Формат)"
    );
    clickAction(envTeacherAgent, { a: "ta-mat-form-toggle" });
    clickAction(envTeacherAgent, { a: "ta-course-detail-tab", tab: "settings" });
    await flushMicrotasks(1);
    const settingsHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      settingsHtml.includes('data-f="ta-course-edit-form"') &&
      settingsHtml.includes('<fieldset class="stu-notch-field">') &&
      settingsHtml.includes('<fieldset class="stu-notch-field is-select">') &&
      settingsHtml.includes('<fieldset class="stu-notch-field is-combo">') &&
      settingsHtml.includes('id="cb-ec-title"') &&
      settingsHtml.includes('class="cb-grp-combo"') &&
      settingsHtml.includes('id="cb-ec-group-draft"') &&
      settingsHtml.includes('aria-multiselectable="true"') &&
      settingsHtml.includes('data-a="ta-ec-group-menu-toggle"') &&
      !settingsHtml.includes("Доступ и приглашение учеников") &&
      !settingsHtml.includes("Инвайт-код:") &&
      !settingsHtml.includes('id="cb-edit-code"'),
      "expected Settings tab to render structured course edit form with notched fields and multi-select group combobox"
    );
    const grpSuggest = globalThis.EGE._ta.filterGroupSuggestions("ЗБ-ИВТ").map((g) => g.code);
    assert(
      grpSuggest.includes("З-Б-ИВТ-23") && grpSuggest.includes("З-Б-ИВТ-22"),
      "expected filterGroupSuggestions('ЗБ-ИВТ') to match hyphenated З-Б-ИВТ-* university groups"
    );
    clickAction(envTeacherAgent, { a: "ta-ec-group-menu-toggle" });
    await flushMicrotasks(1);
    const grpOpenHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      grpOpenHtml.includes('class="cb-grp-combo is-open"') &&
      grpOpenHtml.includes('data-a="ta-ec-group-select-all"'),
      "expected ta-ec-group-menu-toggle to open group suggestions dropdown with Select All action"
    );
    clickAction(envTeacherAgent, { a: "ta-ec-group-toggle", group: "З-Б-ИВТ-22" });
    await flushMicrotasks(1);
    const grpPickedHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      grpPickedHtml.includes('class="cb-grp-combo is-open"') &&
      grpPickedHtml.includes("З-Б-ИВТ-22") &&
      grpPickedHtml.includes('aria-label="Убрать группу З-Б-ИВТ-22"'),
      "expected clicking a group option to add a tag while keeping the multi-select dropdown open"
    );
    clickAction(envTeacherAgent, { a: "ta-ec-group-menu-close" });
    await flushMicrotasks(1);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('class="cb-grp-combo is-open"'),
      "expected ta-ec-group-menu-close to close the multi-select group dropdown"
    );
    clickAction(envTeacherAgent, { a: "ta-ec-group-menu-toggle" });
    await flushMicrotasks(1);
    assert(
      envTeacherAgent.elements.get("main").innerHTML.includes('class="cb-grp-combo is-open"'),
      "expected ta-ec-group-menu-toggle to re-open group dropdown before outside-click test"
    );
    envTeacherAgent.emitDoc("click", { target: { closest: () => null }, preventDefault() {} });
    await flushMicrotasks(2);
    assert(
      !envTeacherAgent.elements.get("main").innerHTML.includes('class="cb-grp-combo is-open"'),
      "expected clicking outside group dropdown on empty area to close the group panel"
    );

    clickAction(envTeacherAgent, { a: "ta-course-detail-tab", tab: "structure" });
    await flushMicrotasks(1);
    const syllabusPptxHtml = envTeacherAgent.elements.get("main").innerHTML;
    assert(
      syllabusPptxHtml.includes('data-a="ta-mod-export-pptx"') &&
      syllabusPptxHtml.includes('data-a="ta-topic-export-pptx"') &&
      syllabusPptxHtml.includes('title="Презентация модуля (.pptx)"') &&
      syllabusPptxHtml.includes('title="Презентация темы (.pptx)"'),
      "expected syllabus rows to render compact presentation logo buttons on modules and topics"
    );

    const modMatch = syllabusPptxHtml.match(/data-a="ta-mod-export-pptx" data-mod="([^"]+)"/);
    const topMatch = syllabusPptxHtml.match(/data-a="ta-topic-export-pptx" data-topic-id="([^"]+)"/);
    assert(modMatch && topMatch, "expected module and topic IDs on presentation export buttons");

    const origFetchTa = globalThis.fetch;
    const pptxCalls = [];
    const pdfCalls = [];
    globalThis.fetch = async (url, opts) => {
      if (String(url).includes("/export-pptx")) {
        const body = JSON.parse((opts && opts.body) || "{}");
        pptxCalls.push({ url: String(url), body });
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({
            ok: true,
            presentation: {
              presentationId: "pptx-demo1",
              filename: body.scopeType === "module" ? "modul-1_demo.pptx" : "tema_demo.pptx",
              downloadUrl: "/api/teacher-agent/presentations/pptx-demo1/download",
              slideCount: body.scopeType === "module" ? 8 : 5,
              scopeType: body.scopeType,
              title: body.scopeType === "module" ? "Модуль 1" : (body.topicTitle || "Тема")
            }
          })
        };
      }
      if (String(url).includes("/export-pdf")) {
        const body = JSON.parse((opts && opts.body) || "{}");
        pdfCalls.push({ url: String(url), body });
        return {
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => ({
            ok: true,
            document: {
              engine: "typst-rust",
              filename: "vektor-tema.pdf",
              title: body.topicTitle || "Тема",
              scopeType: body.scopeType,
              sizeBytes: 12345,
              compileMs: 42.5,
              pageCount: 2,
              dataBase64: "JVBERi0xLjQ="
            }
          })
        };
      }
      return origFetchTa ? origFetchTa(url, opts) : { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
    };
    try {
      clickAction(envTeacherAgent, { a: "ta-mod-export-pptx", mod: modMatch[1] });
      await flushMicrotasks(12);
      clickAction(envTeacherAgent, { a: "ta-topic-export-pptx", topicId: topMatch[1] });
      await flushMicrotasks(12);
      assert(
        pptxCalls.length === 2 &&
        pptxCalls[0].body.scopeType === "module" &&
        Array.isArray(pptxCalls[0].body.topics) && pptxCalls[0].body.topics.length >= 1 &&
        pptxCalls[1].body.scopeType === "topic" &&
        Array.isArray(pptxCalls[1].body.topics) && pptxCalls[1].body.topics.length === 1,
        "expected clicking module and topic PPTX buttons to POST export-pptx with correct scopeType and topics: got " + JSON.stringify(pptxCalls.map((c) => c.body.scopeType)) + " toast=" + envTeacherAgent.elements.get("toast").textContent
      );
      clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: topMatch[1] });
      await flushMicrotasks(1);
      const topicHeadPptxHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        topicHeadPptxHtml.includes("cb-pptx-head-btn") &&
        topicHeadPptxHtml.includes(">PPTX<") &&
        topicHeadPptxHtml.includes('data-a="ta-topic-export-pdf"') &&
        topicHeadPptxHtml.includes(">PDF<"),
        "expected opened topic studio header to render compact PPTX and PDF export buttons"
      );
      clickAction(envTeacherAgent, { a: "ta-topic-export-pdf", topicId: topMatch[1] });
      await flushMicrotasks(12);
      assert(
        pdfCalls.length === 1 &&
        pdfCalls[0].body.scopeType === "topic" &&
        Array.isArray(pdfCalls[0].body.topics) &&
        pdfCalls[0].body.topics.length === 1 &&
        envTeacherAgent.elements.get("toast").textContent.includes("PDF-конспект"),
        "expected clicking PDF button to POST export-pdf with topic scope and update toast"
      );

      // Навигация «Следующий / Предыдущий» между шагами, темами и модулями
      const activeCurNav = globalThis.EGE._ta.getActiveStudioCourse();
      const navHier = globalThis.EGE._ta.normalizeCourseHierarchy((activeCurNav && activeCurNav.templateSteps) || []);
      const sameModIdx = navHier.topics.findIndex((t, i) => i + 1 < navHier.topics.length && t.moduleId === navHier.topics[i + 1].moduleId);
      const crossModIdx = navHier.topics.findIndex((t, i) => i + 1 < navHier.topics.length && t.moduleId !== navHier.topics[i + 1].moduleId);
      assert(sameModIdx >= 0 && crossModIdx >= 0, "expected db course hierarchy to contain both intra-module and cross-module topic transitions");

      const tSameCur = navHier.topics[sameModIdx];
      const tSameNext = navHier.topics[sameModIdx + 1];
      clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: tSameCur.id });
      clickAction(envTeacherAgent, { a: "ta-topic-step-pick", idx: String(Math.max(0, tSameCur.steps.length - 1)) });
      await flushMicrotasks(1);
      const lastStepSameModHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        lastStepSameModHtml.includes('data-a="ta-topic-step-next"') &&
        lastStepSameModHtml.includes("Следующая тема"),
        "expected last step before another topic in same module to label Next button as Следующая тема"
      );
      clickAction(envTeacherAgent, { a: "ta-topic-step-next" });
      await flushMicrotasks(1);
      assert(
        taApi._state.courseTopicId === tSameNext.id && taApi._state.courseStepIdx === 0,
        "expected ta-topic-step-next from last step to advance to step 0 of next topic in same module"
      );

      const tCrossCur = navHier.topics[crossModIdx];
      const tCrossNext = navHier.topics[crossModIdx + 1];
      clickAction(envTeacherAgent, { a: "ta-topic-open", topicId: tCrossCur.id });
      clickAction(envTeacherAgent, { a: "ta-topic-step-pick", idx: String(Math.max(0, tCrossCur.steps.length - 1)) });
      await flushMicrotasks(1);
      const lastStepCrossModHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        lastStepCrossModHtml.includes("Модуль " + tCrossNext.moduleNumber),
        "expected last step of module to label Next button with next module number"
      );
      clickAction(envTeacherAgent, { a: "ta-topic-step-next" });
      await flushMicrotasks(1);
      assert(
        taApi._state.courseTopicId === tCrossNext.id && taApi._state.courseStepIdx === 0,
        "expected ta-topic-step-next across module boundary to open step 0 of first topic in next module"
      );
      clickAction(envTeacherAgent, { a: "ta-topic-step-prev" });
      await flushMicrotasks(1);
      assert(
        taApi._state.courseTopicId === tCrossCur.id &&
        taApi._state.courseStepIdx === Math.max(0, tCrossCur.steps.length - 1),
        "expected ta-topic-step-prev from first step of next module to return to last step of previous module topic"
      );
    } finally {
      globalThis.fetch = origFetchTa;
    }

    // Умный параллельный загрузчик материалов: ретраи чанков + pause/cancel кнопки в форме
    const origFetchSmart = globalThis.fetch;
    const chunkUploadHits = { c0: 0, c1: 0, init: 0, complete: 0 };
    globalThis.fetch = async (url, opts) => {
      const u = String(url || "");
      const m = (opts && opts.method) || "GET";
      if (u === "/api/teacher-agent/uploads/init" && m === "POST") {
        chunkUploadHits.init++;
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            uploadId: "a1b2c3d4e5f6a1b2c3d4e5f6",
            chunkSize: 65536,
            totalChunks: 2,
            uploadedChunks: [],
            uploadedBytes: 0,
            resumed: false,
            engine: "pwrite-parallel-v1"
          })
        };
      }
      if (u.endsWith("/chunks/0") && m === "PUT") {
        chunkUploadHits.c0++;
        return { ok: true, status: 200, json: async () => ({ ok: true, chunkIndex: 0, completedChunks: 1, totalChunks: 2 }) };
      }
      if (u.endsWith("/chunks/1") && m === "PUT") {
        chunkUploadHits.c1++;
        if (chunkUploadHits.c1 === 1) {
          return { ok: false, status: 503, json: async () => ({ detail: "busy" }) };
        }
        return { ok: true, status: 200, json: async () => ({ ok: true, chunkIndex: 1, completedChunks: 2, totalChunks: 2 }) };
      }
      if (u.endsWith("/complete") && m === "POST") {
        chunkUploadHits.complete++;
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            url: "/api/teacher-agent/files/doc-0123456789abcd.mkv",
            filename: "doc-0123456789abcd.mkv",
            originalName: "lecture-4k.mkv",
            ext: "mkv",
            sizeBytes: 90000,
            isImage: false
          })
        };
      }
      return origFetchSmart ? origFetchSmart(url, opts) : { ok: true, status: 200, json: async () => ({ ok: true }) };
    };
    try {
      const progressEvents = [];
      const mockLargeFile = {
        name: "lecture-4k.mkv",
        size: 90000,
        lastModified: 1700000123,
        slice(s, e) { return { size: Math.max(0, e - s) }; }
      };
      const prevForceLocal = taApi._state.forceLocal;
      taApi._state.forceLocal = false;
      const smartRes = await globalThis.EGE._ta.smartUploadFile(mockLargeFile, {
        scope: "material",
        forceChunked: true,
        chunkSize: 65536,
        concurrency: 2,
        onProgress: (ev) => progressEvents.push(ev)
      });
      taApi._state.forceLocal = prevForceLocal;
      assert(
        smartRes && smartRes.ok && smartRes.data && smartRes.data.url === "/api/teacher-agent/files/doc-0123456789abcd.mkv",
        "expected smartUploadFile with transient 503 retry to succeed cleanly"
      );

      // Режим продакшен Rustus TUS 1.0.0: POST /tus -> PATCH /tus/<id> (Upload-Offset) -> GET /uploads/tus/<id>
      const tusHits = { create: 0, patches: [], lookup: 0 };
      const prevFetchInTry = globalThis.fetch;
      globalThis.fetch = async (url, opts) => {
        const u = String(url || "");
        const m = (opts && opts.method) || "GET";
        if (u === "/tus" && m === "POST") {
          tusHits.create++;
          return { ok: true, status: 201, headers: { Location: "/tus/tus-obj-99" }, json: async () => ({}) };
        }
        if (u === "/tus/tus-obj-99" && m === "PATCH") {
          const sentOff = Number(opts && opts.headers && opts.headers["Upload-Offset"]);
          const nextOff = sentOff + Number(opts && opts.body && opts.body.size || 0);
          tusHits.patches.push({ sentOff, nextOff });
          return { ok: true, status: 204, headers: { "Upload-Offset": String(nextOff) } };
        }
        if (u === "/api/teacher-agent/uploads/tus/tus-obj-99" && m === "GET") {
          tusHits.lookup++;
          return {
            ok: true,
            status: 200,
            json: async () => ({
              ok: true,
              url: "https://cdn.vektor.example/course-files/tus-obj-99.mp4",
              filename: "tus-obj-99.mp4",
              originalName: "seminar.mp4",
              ext: "mp4",
              sizeBytes: 90000,
              engine: "rustus-tus-v1"
            })
          };
        }
        return prevFetchInTry ? prevFetchInTry(url, opts) : { ok: false, status: 404, json: async () => ({}) };
      };
      try {
        taApi._state.forceLocal = false;
        const tusProg = [];
        const tusRes = await globalThis.EGE._ta.smartUploadFile(mockLargeFile, {
          scope: "material",
          uploadConfig: { tusEnabled: true, tusEndpoint: "/tus", tusChunkBytes: 65536 },
          onProgress: (ev) => tusProg.push(ev)
        });
        assert(
          tusRes && tusRes.ok && tusRes.data && tusRes.data.engine === "rustus-tus-v1" && tusRes.data.url.includes("tus-obj-99.mp4"),
          "expected smartUploadFile with tusEnabled to complete via Rustus TUS 1.0.0 protocol"
        );
        assert(
          tusHits.create === 1 && tusHits.patches.length === 2 && tusHits.patches[0].sentOff === 0 && tusHits.patches[1].sentOff === 65536 && tusHits.lookup === 1,
          "expected TUS POST + 2 PATCH offsets (0, 65536) + lookup: " + JSON.stringify(tusHits)
        );
        assert(tusProg.some((p) => p.engineLabel === "Rustus TUS" && p.pct === 100), "expected Rustus TUS progress badge telemetry");
      } finally {
        globalThis.fetch = prevFetchInTry;
        taApi._state.forceLocal = prevForceLocal;
      }
      assert(
        chunkUploadHits.init === 1 && chunkUploadHits.c0 === 1 && chunkUploadHits.c1 === 2 && chunkUploadHits.complete === 1,
        "expected chunk 1 to retry once after 503 and finalize once: " + JSON.stringify(chunkUploadHits)
      );
      assert(progressEvents.some((p) => p.pct === 100 && p.stage === "done"), "expected completion progress telemetry");

      clickAction(envTeacherAgent, { a: "ta-course-detail-tab", tab: "materials" });
      taApi._state.matFormOpen = false;
      taApi._state.newMat.uploading = true;
      taApi._state.newMat.uploadName = "big-dataset.zip";
      taApi._state.newMat.uploadPct = 42;
      taApi._state.newMat.uploadStateLabel = "4 потока";
      taApi._state.newMat.uploadStats = "1.2 ГБ / 3 ГБ · 140 МБ/с · ~12 сек";
      clickAction(envTeacherAgent, { a: "ta-mat-form-toggle" });
      await flushMicrotasks(1);
      const matProgHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        matProgHtml.includes('data-a="ta-mat-upload-pause"') &&
        matProgHtml.includes('data-a="ta-mat-upload-cancel"') &&
        matProgHtml.includes("4 потока") &&
        matProgHtml.includes("140 МБ/с"),
        "expected smart uploader progress card with pause/cancel buttons and live stats"
      );
      taApi._state.newMat.uploading = false;
      taApi._state.matFormOpen = false;
    } finally {
      globalThis.fetch = origFetchSmart;
    }

    // Проверка блока преподавателя «Проверка»: 7 оценок без баллов и без ИИ-автопроверки + фильтры + просмотрщик файлов
    const hwReviewApi = globalThis.EGE.views && globalThis.EGE.views.homeworkReview;
    assert(hwReviewApi && typeof hwReviewApi.viewHomeworkReview === "function", "expected EGE.views.homeworkReview to be registered");
    const hwGradeCalls = [];
    const hwSubStub1 = {
      id: "hw-sub-ui-1",
      courseId: "prac",
      courseTitle: "Производственная практика",
      subject: "Производственная практика",
      assignmentTitle: "Отчёт по учебной практике",
      assignmentPrompt: "Подготовьте отчёт в формате DOCX.",
      deliverableFormat: "DOCX",
      deadline: "2026-12-18",
      studentName: "Айсен Николаев",
      groupName: "ИС-21",
      submissionText: "Прикрепляю отчёт по практике.",
      files: [{ name: "otchet_nikolaev.docx", ext: "DOCX", sizeLabel: "3 КБ", url: "/api/teacher-agent/files/doc-d0000000000001.docx" }],
      status: "pending",
      grade: "",
      teacherComment: "",
      submittedAt: "2026-12-02T07:45:00+09:00"
    };
    const hwSubStub2 = {
      id: "hw-sub-ui-2",
      courseId: "hist",
      courseTitle: "История России",
      subject: "История России",
      assignmentTitle: "Конспект: Великие реформы",
      assignmentPrompt: "Фото тетради.",
      deliverableFormat: "PNG",
      deadline: "2026-12-19",
      studentName: "Сардана Иванова",
      groupName: "ГМУ-23",
      submissionText: "",
      files: [{ name: "tetrad_str1.png", ext: "PNG", sizeLabel: "80 КБ", url: "/api/teacher-agent/files/doc-d0000000000002.png" }],
      status: "pending",
      grade: "",
      teacherComment: "",
      submittedAt: "2026-12-02T07:20:00+09:00"
    };
    let hwStubList = [hwSubStub1, hwSubStub2];
    const origFetchHw = globalThis.fetch;
    globalThis.fetch = async (url, opts) => {
      const u = String(url || "");
      const m = (opts && opts.method) || "GET";
      if (u.indexOf("/api/teacher-agent/files/doc-d0000000000001.docx/preview") !== -1 && m === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            kind: "docx",
            blocks: [
              { type: "heading", text: "Отчёт по практике" },
              { type: "paragraph", text: "Итоги прохождения учебной практики." }
            ]
          })
        };
      }
      if (u.indexOf("/api/teacher-agent/homework/submissions/hw-sub-ui-1/grade") !== -1 && m === "PATCH") {
        const body = JSON.parse((opts && opts.body) || "{}");
        hwGradeCalls.push(body);
        hwStubList[0] = Object.assign({}, hwStubList[0], {
          status: body.status,
          grade: body.grade,
          teacherComment: body.teacherComment
        });
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            submission: hwStubList[0],
            stats: { total: 2, pending: body.status === "pending" ? 2 : 1, needsRevision: body.status === "needs_revision" ? 1 : 0, checked: body.status === "checked" ? 1 : 0 }
          })
        };
      }
      if (u.indexOf("/api/teacher-agent/homework/directory") !== -1 && m === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            students: [
              { name: "Айсен Николаев", group: "ИС-21", subject: "Производственная практика", source: "db" },
              { name: "Сардана Иванова", group: "ГМУ-23", subject: "История России", source: "db" }
            ],
            groups: [
              { name: "ИС-21", courseTitle: "Производственная практика", subject: "Производственная практика" },
              { name: "ГМУ-23", courseTitle: "История России", subject: "История России" }
            ],
            subjects: [
              { name: "Производственная практика", kind: "work_type", courseId: "" },
              { name: "История России", kind: "course", courseId: "hist" }
            ],
            assignments: [
              { title: "Отчёт по учебной практике", subject: "Производственная практика", courseId: "" },
              { title: "Конспект: Великие реформы", subject: "История России", courseId: "hist" }
            ]
          })
        };
      }
      if (u.indexOf("/api/teacher-agent/homework/submissions") !== -1 && m === "GET") {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            submissions: hwStubList.slice(),
            stats: { total: 2, pending: 2, needsRevision: 0, checked: 0 }
          })
        };
      }
      return origFetchHw ? origFetchHw(url, opts) : { ok: false, status: 404, json: async () => ({}) };
    };
    try {
      hwReviewApi._state.loaded = false;
      hwReviewApi._state.loading = false;
      hwReviewApi._state.lastScopeKey = "";
      hwReviewApi._state.docPreviews = {};
      clickAction(envTeacherAgent, { a: "go", v: "tutor-homework" });
      await flushMicrotasks(12);
      const hwViewHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        hwViewHtml.includes('id="hw-review-root"') &&
        hwViewHtml.includes("Проверка") &&
        !hwViewHtml.includes("Проверка ДЗ") &&
        !hwViewHtml.includes("Автопроверка") &&
        !hwViewHtml.includes("ИИ-проверка") &&
        !hwViewHtml.includes("hw-model-toggle") &&
        !hwViewHtml.includes("Итоговый балл") &&
        hwViewHtml.includes('id="hw-filter-group"') &&
        hwViewHtml.includes('id="hw-filter-subject"') &&
        hwViewHtml.includes('id="hw-filter-assignment"') &&
        hwViewHtml.includes("Отлично") &&
        hwViewHtml.includes("Хорошо") &&
        hwViewHtml.includes("Удовлетворительно") &&
        hwViewHtml.includes("Неудовлетворительно") &&
        hwViewHtml.includes("Сдано") &&
        hwViewHtml.includes("Не сдано") &&
        hwViewHtml.includes("На доработку") &&
        hwViewHtml.includes("Отчёт по практике") &&
        hwViewHtml.includes('data-a="hw-queue-toggle"') &&
        hwViewHtml.includes('class="hw-viewer-top"') &&
        !hwViewHtml.includes(">Открыть</a>") &&
        hwViewHtml.includes("<span>Скачать</span>") &&
        !hwViewHtml.includes('data-a="hw-nav-prev"') &&
        !hwViewHtml.includes('data-a="hw-nav-next"') &&
        !hwViewHtml.includes('data-a="hw-sub-delete"') &&
        !hwViewHtml.includes("hw-nav-pos"),
        "expected Проверка view to show 7 grades, group/subject/assignment filters, DOCX preview, queue collapse toggle, pinned viewer bar, and no AI or points"
      );

      // Сворачивание и разворачивание левой очереди учеников («свернуть людей»)
      clickAction(envTeacherAgent, { a: "hw-queue-toggle" });
      await flushMicrotasks(2);
      const collapsedQueueHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        collapsedQueueHtml.includes("hw-sheet is-queue-collapsed") &&
        collapsedQueueHtml.includes("Список (2)"),
        "expected hw-queue-toggle to collapse student list and show Список (N) button"
      );
      clickAction(envTeacherAgent, { a: "hw-queue-toggle" });
      await flushMicrotasks(2);
      assert(
        !envTeacherAgent.elements.get("main").innerHTML.includes("is-queue-collapsed"),
        "expected second hw-queue-toggle click to expand student list"
      );

      // Выбор статуса (Ждут / Доработка / Проверено) не должен показывать кнопку «Сбросить», а селекты используют ровные .hw-select-wrap + .hw-select-chev
      for (const stVal of ["pending", "needs_revision", "checked"]) {
        clickAction(envTeacherAgent, { a: "hw-filter-status", status: stVal });
        await flushMicrotasks(1);
        const stHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          !stHtml.includes('data-a="hw-filters-reset"'),
          `expected status tab ${stVal} alone not to show Сбросить button`
        );
      }
      clickAction(envTeacherAgent, { a: "hw-filter-status", status: "all" });
      await flushMicrotasks(1);

      // Открытие кастомного выпадающего меню .hw-select-btn и выбор группы ГМУ-23
      clickAction(envTeacherAgent, { a: "hw-select-toggle", menu: "group" });
      await flushMicrotasks(1);
      const openDropHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        openDropHtml.includes("hw-select-menu") && !openDropHtml.includes("<select "),
        "expected custom .hw-select-menu listbox instead of native <select> in Проверка"
      );
      clickAction(envTeacherAgent, { a: "hw-select-pick", menu: "group", val: "ГМУ-23" });
      await flushMicrotasks(2);
      const pickedHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        pickedHtml.includes("Сардана Иванова") &&
        !pickedHtml.includes("hw-select-menu") &&
        pickedHtml.includes('data-a="hw-filters-reset"'),
        "expected picking ГМУ-23 from dropdown menu to filter queue, close menu, and show Сбросить"
      );
      clickAction(envTeacherAgent, { a: "hw-filters-reset" });
      await flushMicrotasks(1);

      // Фильтр по группе ГМУ-23 через handleInput должен оставить Сардану Иванову и убрать Айсена Николаева из очереди, и показать кнопку Сбросить
      hwReviewApi.handleInput({ dataset: { hwInput: "filterGroup" }, value: "ГМУ-23" });
      await flushMicrotasks(2);
      const filteredHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        filteredHtml.includes("Сардана Иванова") &&
        filteredHtml.includes("tetrad_str1.png") &&
        !filteredHtml.includes("Айсен Николаев") &&
        filteredHtml.includes('data-a="hw-filters-reset"') &&
        (filteredHtml.match(/class="hw-select-chev"/g) || []).length === 3 &&
        filteredHtml.includes('data-a="hw-viewer-fit-toggle"') &&
        filteredHtml.includes("is-fit-page") &&
        filteredHtml.includes(">Открыть</a>") &&
        filteredHtml.includes("<span>Скачать</span>"),
        "expected group filter to narrow list to ГМУ-23, show Сбросить button and 3 custom chevrons, include fit toggle, and show Открыть + Скачать for PNG"
      );
      clickAction(envTeacherAgent, { a: "hw-viewer-fit-toggle" });
      await flushMicrotasks(2);
      const widthFitHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        widthFitHtml.includes("is-fit-width") &&
        widthFitHtml.includes("Вся страница"),
        "expected hw-viewer-fit-toggle to switch viewer from full-page to fit-width mode"
      );
      clickAction(envTeacherAgent, { a: "hw-viewer-fit-toggle" });
      await flushMicrotasks(2);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("is-fit-page"),
        "expected second hw-viewer-fit-toggle click to restore full-page fit"
      );

      // Zoom toolbar controls in inline viewer + fullscreen lightbox (75%..500%)
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes('data-a="hw-zoom-menu-toggle" data-target="viewer"') &&
        envTeacherAgent.elements.get("main").innerHTML.includes(">100%</button>"),
        "expected inline viewer top bar to show 100% zoom control"
      );
      clickAction(envTeacherAgent, { a: "hw-zoom-menu-toggle", target: "viewer" });
      await flushMicrotasks(1);
      const inlineZoomMenuHtml = envTeacherAgent.elements.get("main").innerHTML;
      for (const lvl of [75, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300, 400, 500]) {
        assert(
          inlineZoomMenuHtml.includes(`data-zoom="${lvl}"`) && inlineZoomMenuHtml.includes(`>${lvl}%</button>`),
          `expected zoom menu preset ${lvl}%`
        );
      }
      clickAction(envTeacherAgent, { a: "hw-zoom-set", target: "viewer", zoom: "150" });
      await flushMicrotasks(1);
      const zoomedInlineHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        zoomedInlineHtml.includes("is-zoomed") && zoomedInlineHtml.includes('style="width: 150%;"') && zoomedInlineHtml.includes(">150%</button>"),
        "expected selecting 150% inline zoom to scale viewer to 150% and enable is-zoomed"
      );
      clickAction(envTeacherAgent, { a: "hw-zoom-out", target: "viewer" });
      await flushMicrotasks(1);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes(">125%</button>"),
        "expected hw-zoom-out from 150% to step to 125%"
      );
      clickAction(envTeacherAgent, { a: "hw-viewer-fit-toggle" });
      await flushMicrotasks(1);
      assert(
        !envTeacherAgent.elements.get("main").innerHTML.includes("is-zoomed") &&
        envTeacherAgent.elements.get("main").innerHTML.includes(">100%</button>"),
        "expected hw-viewer-fit-toggle to reset inline zoom to 100%"
      );

      clickAction(envTeacherAgent, { a: "hw-img-lightbox", url: "/api/teacher-agent/files/demo-page-1?v=220", name: "lab3_ohm_petrov.pdf · стр. 1" });
      await flushMicrotasks(1);
      const lbInitHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        lbInitHtml.includes("hw-lightbox-zoom-slot") &&
        lbInitHtml.includes("hw-zoom-ctrl is-dark") &&
        lbInitHtml.includes('data-a="hw-lightbox-noop"') &&
        lbInitHtml.includes("--hw-lb-zoom: 1;"),
        "expected lightbox top bar to render centered zoom control at 100% and canvas noop wrapper"
      );
      clickAction(envTeacherAgent, { a: "hw-lightbox-noop" });
      await flushMicrotasks(1);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("hw-lightbox-img"),
        "expected clicking lightbox image canvas not to close lightbox"
      );
      clickAction(envTeacherAgent, { a: "hw-zoom-in", target: "lightbox" });
      await flushMicrotasks(1);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes(">110%</button>") &&
        envTeacherAgent.elements.get("main").innerHTML.includes("--hw-lb-zoom: 1.1;"),
        "expected lightbox zoom-in from 100% to step to 110%"
      );
      clickAction(envTeacherAgent, { a: "hw-zoom-set", target: "lightbox", zoom: "500" });
      await flushMicrotasks(1);
      clickAction(envTeacherAgent, { a: "hw-zoom-in", target: "lightbox" });
      await flushMicrotasks(1);
      const lbMaxHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        lbMaxHtml.includes(">500%</button>") &&
        lbMaxHtml.includes("--hw-lb-zoom: 5;") &&
        lbMaxHtml.includes('data-a="hw-zoom-in" data-target="lightbox" title="Увеличить масштаб (+)" aria-label="Увеличить масштаб" disabled'),
        "expected lightbox zoom to clamp at 500% maximum"
      );
      clickAction(envTeacherAgent, { a: "hw-zoom-set", target: "lightbox", zoom: "75" });
      await flushMicrotasks(1);
      clickAction(envTeacherAgent, { a: "hw-zoom-out", target: "lightbox" });
      await flushMicrotasks(1);
      const lbMinHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        lbMinHtml.includes(">75%</button>") &&
        lbMinHtml.includes("--hw-lb-zoom: 0.75;") &&
        lbMinHtml.includes('data-a="hw-zoom-out" data-target="lightbox" title="Уменьшить масштаб (−)" aria-label="Уменьшить масштаб" disabled'),
        "expected lightbox zoom to clamp at 75% minimum"
      );
      clickAction(envTeacherAgent, { a: "hw-lightbox-close" });
      await flushMicrotasks(1);
      assert(
        !envTeacherAgent.elements.get("main").innerHTML.includes("hw-lightbox-img"),
        "expected hw-lightbox-close to close lightbox"
      );

      clickAction(envTeacherAgent, { a: "hw-filters-reset" });
      await flushMicrotasks(2);

      // Компактная форма добавления работы + поиск учеников/групп/видов работ из БД
      clickAction(envTeacherAgent, { a: "hw-add-toggle" });
      await flushMicrotasks(4);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("hw-add-row-top") &&
        envTeacherAgent.elements.get("main").innerHTML.includes('<fieldset class="stu-notch-field is-combo hw-combo">') &&
        envTeacherAgent.elements.get("main").innerHTML.includes('id="hw-new-student"'),
        "expected compact hw-add-panel with notched hw-add-row-top and DB combobox inputs"
      );
      hwReviewApi.handleInput({ dataset: { hwInput: "newStudent" }, value: "Сардана" });
      await flushMicrotasks(2);
      const stuComboHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        stuComboHtml.includes("hw-combo-menu") &&
        stuComboHtml.includes('data-a="hw-add-pick-student"') &&
        stuComboHtml.includes("Сардана Иванова") &&
        stuComboHtml.includes("ГМУ-23"),
        "expected typing student name to show matching DB student and group badge"
      );
      clickAction(envTeacherAgent, { a: "hw-add-pick-student", name: "Сардана Иванова", group: "ГМУ-23", subject: "История России" });
      await flushMicrotasks(2);
      assert(
        hwReviewApi._state.newWork.studentName === "Сардана Иванова" &&
        hwReviewApi._state.newWork.groupName === "ГМУ-23" &&
        hwReviewApi._state.newWork.subject === "История России",
        "expected picking DB student to auto-fill group and subject"
      );
      hwReviewApi.handleInput({ dataset: { hwInput: "newSubject" }, value: "практика" });
      await flushMicrotasks(2);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("Производственная практика"),
        "expected subject/work-type search to suggest Производственная практика"
      );
      clickAction(envTeacherAgent, { a: "hw-add-pick-subject", val: "Учебная практика" });
      await flushMicrotasks(1);
      hwReviewApi.handleInput({ dataset: { hwInput: "newTitle" }, value: "Отчёт" });
      await flushMicrotasks(2);
      assert(
        envTeacherAgent.elements.get("main").innerHTML.includes("Отчёт по учебной практике"),
        "expected assignment search to suggest Отчёт по учебной практике"
      );
      clickAction(envTeacherAgent, { a: "hw-add-toggle" });
      await flushMicrotasks(1);

      // Выбор первой работы, оценка «Отлично» и сохранение
      clickAction(envTeacherAgent, { a: "hw-sub-pick", id: "hw-sub-ui-1" });
      await flushMicrotasks(2);
      clickAction(envTeacherAgent, { a: "hw-grade-pick", id: "hw-sub-ui-1", grade: "excellent" });
      hwReviewApi.handleInput({ dataset: { hwInput: "comment" }, value: "Отчёт оформлен аккуратно." });
      clickAction(envTeacherAgent, { a: "hw-grade-save", id: "hw-sub-ui-1" });
      await flushMicrotasks(6);
      assert(
        hwGradeCalls.length === 1 &&
        hwGradeCalls[0].grade === "excellent" &&
        hwGradeCalls[0].status === "checked" &&
        hwGradeCalls[0].teacherComment === "Отчёт оформлен аккуратно." &&
        envTeacherAgent.elements.get("main").innerHTML.includes("Отлично"),
        "expected saving grade to send grade=excellent without numeric score"
      );

      // Оценка «На доработку»
      clickAction(envTeacherAgent, { a: "hw-grade-pick", id: "hw-sub-ui-1", grade: "revision" });
      clickAction(envTeacherAgent, { a: "hw-grade-save", id: "hw-sub-ui-1" });
      await flushMicrotasks(6);
      assert(
        hwGradeCalls.length === 2 &&
        hwGradeCalls[1].grade === "revision" &&
        hwGradeCalls[1].status === "needs_revision",
        "expected На доработку to map to status=needs_revision and grade=revision"
      );

      // Для PPTX-файла в панели просмотрщика остаётся только кнопка «Скачать» без дублирующей «Открыть»
      hwReviewApi._state.submissions.push({
        id: "hw-sub-ui-pptx",
        studentName: "Вася",
        groupName: "ПШЫВФ",
        subject: "Базы данных",
        assignmentTitle: "Презентация",
        status: "pending",
        grade: "",
        files: [{ name: "tema_sql.pptx", ext: "PPTX", sizeLabel: "43 КБ", url: "/api/teacher-agent/files/doc-d0000000000003.pptx" }],
        submittedAt: "2026-12-02T06:07:00+09:00"
      });
      clickAction(envTeacherAgent, { a: "hw-sub-pick", id: "hw-sub-ui-pptx" });
      await flushMicrotasks(2);
      const pptxViewHtml = envTeacherAgent.elements.get("main").innerHTML;
      assert(
        pptxViewHtml.includes("tema_sql.pptx") &&
        !pptxViewHtml.includes(">Открыть</a>") &&
        pptxViewHtml.includes("<span>Скачать</span>"),
        "expected PPTX viewer toolbar to render only Скачать without duplicate Открыть"
      );
      hwReviewApi._state.submissions = hwReviewApi._state.submissions.filter((s) => s.id !== "hw-sub-ui-pptx");
    } finally {
      globalThis.fetch = origFetchHw;
    }

    // Проверка UI объявления: несуществующая группа -> выбор существующей -> 3 кнопки (Чат группы, WhatsApp, Telegram)
    {
      const prevFetchAnn = globalThis.fetch;
      const prevWinOpen = globalThis.window && globalThis.window.open;
      const annPosts = [];
      const openUrls = [];
      if (globalThis.window) {
        globalThis.window.open = (u) => { openUrls.push(String(u)); return {}; };
      }
      globalThis.fetch = async (url, opts) => {
        const u = String(url || "");
        if (u.includes("/api/teacher-agent/announcements/send-chat")) {
          const payload = JSON.parse((opts && opts.body) || "{}");
          annPosts.push(payload);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              courseId: payload.courseId,
              courseTitle: "Базы данных",
              groupName: payload.groupName,
              displayName: "З-Б-ИВТ-23",
              summary: "Объявление отправлено в чат группы З-Б-ИВТ-23."
            })
          };
        }
        if (u.includes("/api/teacher-agent/state")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              chatSessions: [{ id: "chat-ann-1", title: "Объявление" }],
              workSessions: []
            })
          };
        }
        return prevFetchAnn ? prevFetchAnn(url, opts) : { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
      };
      try {
        clickAction(envTeacherAgent, { a: "go", v: "teacher-agent" });
        await flushMicrotasks(2);
        taApi._state.mainMode = "chat";
        taApi._state.activeChatSessionId = "chat-ann-1";
        taApi._state.chatMessages = [
          { role: "user", content: "Сделай объявление для ФИ-99 по практике JOIN" },
          {
            id: "msg-ann-1",
            role: "assistant",
            content: "Группа «ФИ-99» не найдена среди ваших учебных групп.",
            announcementProposal: {
              kind: "announcement",
              groupStatus: "not_found",
              requestedGroup: "ФИ-99",
              groupError: "Группа «ФИ-99» не найдена среди ваших учебных групп.",
              selectedGroupKey: "",
              courseId: "",
              courseTitle: "",
              groupName: "",
              displayName: "",
              existingGroups: [
                {
                  key: "db::ИС-21",
                  courseId: "db",
                  courseTitle: "Базы данных",
                  groupName: "ИС-21",
                  displayName: "З-Б-ИВТ-23",
                  nextLessonDate: "02.12.2026 09:00–10:30",
                  confirmedDeadline: ""
                },
                {
                  key: "da::ПИ-22",
                  courseId: "da",
                  courseTitle: "Анализ данных",
                  groupName: "ПИ-22",
                  displayName: "Б-ПИ-22",
                  nextLessonDate: "02.12.2026 11:00–12:30",
                  confirmedDeadline: ""
                }
              ],
              topic: "Практика JOIN",
              eventDate: "",
              deadline: "",
              announcementText: "Объявление\nТема: Практика JOIN"
            }
          }
        ];
        taApi._state.messages = taApi._state.chatMessages;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(2);
        const html0 = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          html0.includes("ta-ann-warn") &&
          html0.includes("ФИ-99") &&
          html0.includes('data-a="ta-ann-group"') &&
          html0.includes('data-a="ta-ann-send-chat"') &&
          html0.includes('data-a="ta-ann-send-wa"') &&
          html0.includes('data-a="ta-ann-send-tg"'),
          "expected announcement card with not_found warning, existing group chips and 3 delivery buttons"
        );

        clickAction(envTeacherAgent, { a: "ta-ann-group", msgIdx: "1", groupKey: "db::ИС-21" });
        await flushMicrotasks(2);
        taApi.onInput("05.12.2026 15:00", "ta-ann-date-1", { taInput: "annDate", msgIdx: "1" });
        taApi.onInput("до 10.12.2026", "ta-ann-deadline-1", { taInput: "annDeadline", msgIdx: "1" });
        const ui1 = taApi._state.chatMessages[1].announcementProposal.uiState;
        assert(
          ui1.body.includes("Объявление для группы З-Б-ИВТ-23") &&
          ui1.body.includes("Дата: 05.12.2026 15:00") &&
          ui1.body.includes("Срок: до 10.12.2026"),
          "expected selecting group + typing date/deadline to update announcement text: " + ui1.body
        );

        clickAction(envTeacherAgent, { a: "ta-ann-send-wa", msgIdx: "1" });
        await flushMicrotasks(4);
        clickAction(envTeacherAgent, { a: "ta-ann-send-tg", msgIdx: "1" });
        await flushMicrotasks(4);
        assert(
          openUrls.some((u) => u.startsWith("https://wa.me/?text=")) &&
          openUrls.some((u) => u.startsWith("https://web.telegram.org")) &&
          taApi._state.lastExternalShare &&
          taApi._state.lastExternalShare.channel === "telegram" &&
          taApi._state.lastExternalShare.url === "https://web.telegram.org/",
          "expected WhatsApp and Telegram buttons to copy and open external messenger URLs: " + JSON.stringify(openUrls)
        );

        clickAction(envTeacherAgent, { a: "ta-ann-send-chat", msgIdx: "1" });
        await flushMicrotasks(16);
        assert(
          annPosts.length === 1 &&
          annPosts[0].courseId === "db" &&
          annPosts[0].groupName === "ИС-21" &&
          envTeacherAgent.elements.get("main").innerHTML.includes('data-a="tc-open-group-chat"'),
          "expected send-chat button to POST announcement to group chat and render open-group-chat action"
        );

        // Проверка гидратации сохранённого объявления после перезагрузки страницы (sentAnnouncement в meta)
        const hydratedAnnMsg = globalThis.EGE._ta.mapServerMsgToUi({
          id: "msg-ann-reloaded",
          role: "assistant",
          content: "Группа «ФИ-99» не найдена среди ваших учебных групп.",
          meta: {
            announcementProposal: {
              kind: "announcement",
              groupStatus: "not_found",
              requestedGroup: "ФИ-99",
              groupError: "Группа «ФИ-99» не найдена среди ваших учебных групп.",
              selectedGroupKey: "",
              existingGroups: [
                { key: "db::ИС-21", courseId: "db", courseTitle: "Базы данных", groupName: "ИС-21", displayName: "З-Б-ИВТ-23" }
              ],
              topic: "Практика JOIN",
              eventDate: "",
              deadline: "",
              announcementText: "Объявление\nТема: Практика JOIN"
            },
            sentAnnouncement: {
              ok: true,
              courseId: "db",
              courseTitle: "Базы данных",
              groupName: "ИС-21",
              displayName: "З-Б-ИВТ-23",
              selectedGroupKey: "db::ИС-21",
              topic: "Практика JOIN",
              eventDate: "05.12.2026 15:00",
              deadline: "до 10.12.2026",
              body: "Объявление для группы З-Б-ИВТ-23\nТема: Практика JOIN\nДата: 05.12.2026 15:00\nСрок: до 10.12.2026",
              summary: "Объявление отправлено в чат группы З-Б-ИВТ-23 (курс «Базы данных»)."
            }
          }
        });
        taApi._state.chatMessages = [
          { role: "user", content: "Сделай объявление для ФИ-99 по практике JOIN" },
          hydratedAnnMsg
        ];
        taApi._state.messages = taApi._state.chatMessages;
        clickAction(envTeacherAgent, { a: "ta-main-mode", mode: "chat" });
        await flushMicrotasks(2);
        const relHtml = envTeacherAgent.elements.get("main").innerHTML;
        const waBtnDisabled = /data-a="ta-ann-send-wa"[^>]*disabled/.test(relHtml);
        const tgBtnDisabled = /data-a="ta-ann-send-tg"[^>]*disabled/.test(relHtml);
        assert(
          !relHtml.includes('class="ta-ann-warn"') &&
          relHtml.includes('value="05.12.2026 15:00"') &&
          relHtml.includes('value="до 10.12.2026"') &&
          relHtml.includes("Объявление для группы З-Б-ИВТ-23") &&
          relHtml.includes("ta-prop-done") &&
          relHtml.includes('data-a="tc-open-group-chat"') &&
          !waBtnDisabled &&
          !tgBtnDisabled,
          "expected reloaded announcementProposal with sentAnnouncement to hydrate selected group, inputs, body and keep WA/TG buttons enabled"
        );
      } finally {
        globalThis.fetch = prevFetchAnn;
        if (globalThis.window) {
          if (typeof prevWinOpen === "undefined") delete globalThis.window.open;
          else globalThis.window.open = prevWinOpen;
        }
      }
    }

    // Проверка объединённого мобильного drawer (разделы + чаты + поиск + новый чат) и раскрытия композера при фокусе
    {
      const mobTaState = globalThis.EGE.views.teacherAgent._state;
      const prevSessionsSnap = Array.isArray(mobTaState.data.chatSessions) ? mobTaState.data.chatSessions.slice() : [];
      const prevMsgsSnap = Array.isArray(mobTaState.chatMessages) ? mobTaState.chatMessages.slice() : [];
      try {
        mobTaState.data.chatSessions = [
          { id: "mob-c-pin", title: "Закреплённый урок", isPinned: true, sortOrder: 10 },
          { id: "mob-c-reg", title: "План занятия", isPinned: false, sortOrder: 20 }
        ];
        clickAction(envTeacherAgent, { a: "mob-drawer-toggle" });
        await flushMicrotasks(1);
        const drawerHtml = envTeacherAgent.elements.get("mobile-drawer").innerHTML;
        const topTaModeEl = envTeacherAgent.elements.get("top-ta-mode");
        assert(
          envTeacherAgent.body.classList.contains("is-mob-drawer-open") === true &&
          !topTaModeEl.hidden &&
          topTaModeEl.innerHTML.includes("top-ta-mode-seg") &&
          topTaModeEl.innerHTML.includes("Чаты") &&
          topTaModeEl.innerHTML.includes("Проекты") &&
          !drawerHtml.includes("mob-drawer-ta-seg") &&
          !drawerHtml.includes('data-v="teacher-agent"') &&
          !drawerHtml.includes('data-a="notif-open"') &&
          drawerHtml.includes("Календарь") &&
          drawerHtml.includes("Общение") &&
          drawerHtml.includes("Ещё") &&
          drawerHtml.includes('data-a="mob-drawer-more-toggle"') &&
          !drawerHtml.includes("Заявки") &&
          !drawerHtml.includes("Курсы") &&
          !drawerHtml.includes("Проверка") &&
          drawerHtml.includes("Закреплённое") &&
          drawerHtml.includes("Чаты") &&
          drawerHtml.includes("Закреплённый урок") &&
          drawerHtml.includes("План занятия") &&
          drawerHtml.includes('id="mob-drawer-new-chat"') &&
          drawerHtml.includes("Новый чат"),
          "expected mob-drawer-toggle to open drawer with Календарь/Общение/Ещё collapsed, without ИИ/notifications, while top-ta-mode renders centered Чаты/Проекты pill switcher"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-more-toggle" });
        await flushMicrotasks(1);
        const drawerMoreHtml = envTeacherAgent.elements.get("mobile-drawer").innerHTML;
        assert(
          drawerMoreHtml.includes('id="mob-drawer-more-list"') &&
          drawerMoreHtml.includes("Заявки") &&
          drawerMoreHtml.includes("Ученики") &&
          drawerMoreHtml.includes("Поиск") &&
          drawerMoreHtml.includes("Курсы") &&
          drawerMoreHtml.includes("Проверка") &&
          drawerMoreHtml.includes("Свернуть"),
          "expected clicking mob-drawer-more-toggle to expand Заявки/Ученики/Поиск/Курсы/Проверка inline plus Свернуть toggle"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-more-toggle" });
        await flushMicrotasks(1);
        const collapsedMoreHtml = envTeacherAgent.elements.get("mobile-drawer").innerHTML;
        assert(
          !collapsedMoreHtml.includes('id="mob-drawer-more-list"') &&
          collapsedMoreHtml.includes("Ещё") &&
          !collapsedMoreHtml.includes("Свернуть"),
          "expected clicking mob-drawer-more-toggle again to collapse #mob-drawer-more-list back to Ещё"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-ta-mode", mode: "work" });
        await flushMicrotasks(1);
        assert(
          topTaModeEl.innerHTML.includes('data-mode="work" aria-pressed="true"'),
          "expected clicking top switcher Проекты to update #top-ta-mode active pill"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-ta-mode", mode: "chat" });
        await flushMicrotasks(1);
        assert(
          topTaModeEl.innerHTML.includes('data-mode="chat" aria-pressed="true"'),
          "expected clicking top switcher Чаты to switch #top-ta-mode active pill back"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-search-toggle" });
        await flushMicrotasks(1);
        const drawerSearchHtml = envTeacherAgent.elements.get("mobile-drawer").innerHTML;
        assert(
          drawerSearchHtml.includes("mob-drawer-search-box") &&
          drawerSearchHtml.includes('id="mob-drawer-search-inp"'),
          "expected mob-drawer-search-toggle to render pill .mob-drawer-search-box with #mob-drawer-search-inp"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-search-clear" });
        await flushMicrotasks(1);
        assert(
          !envTeacherAgent.elements.get("mobile-drawer").innerHTML.includes('id="mob-drawer-search-inp"'),
          "expected clicking mob-drawer-search-clear while empty to close drawer search input"
        );
        clickAction(envTeacherAgent, { a: "mob-drawer-new-chat" });
        await flushMicrotasks(1);
        const idleComposerHtml = envTeacherAgent.elements.get("main").innerHTML;
        assert(
          !envTeacherAgent.body.classList.contains("is-mob-drawer-open") &&
          idleComposerHtml.includes('enterkeyhint="send"') &&
          !idleComposerHtml.includes("ta-ag-composer is-mobile-expanded"),
          "expected mob-drawer-new-chat to close drawer and render collapsed mobile composer with enterkeyhint=send"
        );
        envTeacherAgent.emitDoc("focusin", { target: { id: "ta-chat-input" } });
        assert(
          mobTaState.mobileComposerExpanded === true &&
          globalThis.EGE.views.teacherAgent.viewTeacherAgent().includes("ta-ag-composer is-mobile-expanded"),
          "expected expanded composer markup to include is-mobile-expanded when mobileComposerExpanded=true"
        );
        envTeacherAgent.emitDoc("click", { target: { closest: () => null }, preventDefault() {} });
        await flushMicrotasks(1);
        assert(
          mobTaState.mobileComposerExpanded === false &&
          !globalThis.EGE.views.teacherAgent.viewTeacherAgent().includes("ta-ag-composer is-mobile-expanded"),
          "expected clicking outside empty mobile composer to collapse mobileComposerExpanded back to false"
        );
        globalThis.EGE.views.teacherAgent.onInput("П", "ta-chat-input", { taInput: "chatInput" });
        assert(
          mobTaState.mobileComposerExpanded === true &&
          globalThis.EGE.views.teacherAgent.viewTeacherAgent().includes("ta-ag-composer is-mobile-expanded has-content"),
          "expected typing the first character in mobile composer to mark composer expanded and has-content for send button"
        );
        globalThis.EGE.views.teacherAgent.onInput("", "ta-chat-input", { taInput: "chatInput" });
        assert(
          !globalThis.EGE.views.teacherAgent.viewTeacherAgent().includes("has-content"),
          "expected clearing composer input to remove has-content class"
        );
        mobTaState.mobileComposerExpanded = false;
      } finally {
        mobTaState.data.chatSessions = prevSessionsSnap;
        mobTaState.chatMessages = prevMsgsSnap;
      }
    }

    // Проверка GitHub-авторизации/регистрации, привязки в профиле и Remote (Google Drive / GitHub) в ИИ-ассистенте
    {
      const githubPosts = [];
      const envGhAuth = installGlobals({
        host: { backend: true },
        fetch: async (url) => {
          if (url === "/api/me") {
            return {
              ok: true,
              status: 200,
              headers: { get: () => "application/json" },
              json: async () => ({ user: null, providers: { local: true, phone: true, google: true, github: true, telegram: false } })
            };
          }
          if (url === "/api/tutors?limit=200") {
            return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true, tutors: [] }) };
          }
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(8);
      clickAction(envGhAuth, { a: "auth-modal-open" });
      await flushMicrotasks(2);
      const ghLoginHtml = envGhAuth.elements.get("modal-root").innerHTML;
      assert(
        ghLoginHtml.includes('href="/api/auth/github/start?role=student&amp;next=%2F"') &&
        ghLoginHtml.includes("Продолжить через GitHub"),
        "expected auth login modal to include server GitHub OAuth anchor"
      );
      clickAction(envGhAuth, { a: "auth-tab", tab: "register" });
      await flushMicrotasks(2);
      const ghRegHtml = envGhAuth.elements.get("modal-root").innerHTML;
      assert(
        ghRegHtml.includes('href="/api/auth/github/start?role=student&amp;next=%2F"') &&
        ghRegHtml.includes("Google, GitHub"),
        "expected auth register modal to include GitHub option"
      );

      // Профиль ученика и преподавателя: отображается привязка GitHub
      const envStuGh = installGlobals({
        host: { backend: true },
        fetch: async (url) => {
          const j = (body) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
          if (url === "/api/me") {
            return j({
              user: { id: "u-stu-gh", username: "stu_gh", displayName: "Ольга", authProvider: "local", linkedProviders: { github: { connected: false } } },
              providers: { local: true, phone: true, google: false, github: true, telegram: false }
            });
          }
          if (url === "/api/docs") return j({ docs: { profile: { name: "Ольга", contactVerified: true, phone: "+79142100001" } } });
          if (url === "/api/telegram/status") return j({ ok: true, linked: false, binding: null });
          if (url === "/api/tutors?limit=200") return j({ ok: true, tutors: [] });
          if (url === "/api/market/state") return j({ ok: true, wallet: { balanceRub: 0 }, bookings: [], notifications: [] });
          if (url.indexOf("/api/chats") === 0) return j({ ok: true, chats: [], unreadTotal: 0 });
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(10);
      clickAction(envStuGh, { a: "go", v: "profile" });
      await flushMicrotasks(3);
      const stuProfGhHtml = envStuGh.elements.get("main").innerHTML;
      assert(
        stuProfGhHtml.includes('href="/api/auth/github/start?mode=link&scope=repo&role=student&next=') &&
        stuProfGhHtml.includes(">Привязать GitHub</a>"),
        "expected student profile Linked Accounts to expose GitHub OAuth link button"
      );

      // Remote-проект в Teacher Agent: панели Google Drive и GitHub + импорт + сохранение remoteConfig
      const remoteCalls = [];
      const createdProjects = [];
      const envRemoteTa = installGlobals({
        host: { backend: true, demoMode: true, site: "tutor", view: "teacher-agent" },
        fetch: async (url, opts) => {
          const j = (body) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
          const reqBody = (opts && opts.body && typeof opts.body === "string") ? JSON.parse(opts.body) : null;
          remoteCalls.push({ url, reqBody });
          if (url === "/api/me") {
            return j({ ok: true, user: { id: 89, username: "ta_remote", displayName: "Иван", role: "tutor", phone: "+79142100521" }, providers: { local: true, phone: true } });
          }
          if (url === "/api/docs") {
            return j({ ok: true, docs: { profile: { name: "Иван", role: "tutor", workspaceMode: "tutor" } } });
          }
          if (url.indexOf("/api/teacher-agent/state") === 0) {
            return j({
              ok: true,
              scope: "demo",
              courses: [],
              schedule: [],
              materials: [],
              drafts: [],
              publications: [],
              presentations: [],
              groupMessages: [],
              traces: [],
              chatSessions: [],
              workSessions: [],
              workProjects: createdProjects,
              remoteConnections: { gdrive: { connected: false }, github: { connected: false } },
              remoteOauth: { google: true, github: true },
              config: { availableModels: [] }
            });
          }
          if (url === "/api/teacher-agent/remote/gdrive/import") {
            githubPosts.push(reqBody);
            return j({
              ok: true,
              source: { connected: true, id: "gd-123", kind: "doc", name: "Drive_Spec.txt", url: reqBody.urlOrId, syncedCount: 1, mode: "public_link" },
              files: [{ name: "Drive_Spec.txt", content: "Spec content", size: 12 }]
            });
          }
          if (url === "/api/teacher-agent/remote/github/import") {
            return j({
              ok: true,
              source: { connected: true, repo: "octo/course", branch: "main", subpath: "", url: "https://github.com/octo/course", syncedCount: 1, mode: "public" },
              files: [{ name: "README.md", content: "# Octo Course", size: 13 }]
            });
          }
          if (url === "/api/teacher-agent/work-projects") {
            const p = Object.assign({ id: "proj-rem-1", isPinned: false, sortOrder: 10 }, reqBody || {});
            createdProjects.push(p);
            return j({ ok: true, project: p });
          }
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(10);
      clickAction(envRemoteTa, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(2);
      clickAction(envRemoteTa, { a: "ta-project-form-toggle" });
      await flushMicrotasks(2);
      clickAction(envRemoteTa, { a: "ta-proj-source-mode", mode: "remote" });
      await flushMicrotasks(2);

      // Google Drive sub-panel
      clickAction(envRemoteTa, { a: "ta-proj-remote-action", kind: "gdrive" });
      await flushMicrotasks(2);
      const gdPanelHtml = envRemoteTa.elements.get("side-ta-slot").innerHTML;
      assert(
        gdPanelHtml.includes('id="ta-remote-panel-gdrive"') &&
        gdPanelHtml.includes('href="/api/auth/google/start?mode=link&scope=drive'),
        "expected clicking Google Drive to open interactive panel with Drive OAuth link"
      );
      globalThis.EGE.views.teacherAgent.onInput("https://docs.google.com/document/d/gd-123/edit", "ta-proj-gdrive-url", { taInput: "projGdriveUrl" });
      clickAction(envRemoteTa, { a: "ta-remote-gdrive-import" });
      await flushMicrotasks(8);

      // GitHub sub-panel
      clickAction(envRemoteTa, { a: "ta-proj-remote-action", kind: "github" });
      await flushMicrotasks(2);
      const ghPanelHtml = envRemoteTa.elements.get("side-ta-slot").innerHTML;
      assert(
        ghPanelHtml.includes('id="ta-remote-panel-github"') &&
        ghPanelHtml.includes('href="/api/auth/github/start?mode=link&scope=repo') &&
        ghPanelHtml.includes("Drive_Spec.txt"),
        "expected clicking GitHub to open interactive panel while preserving imported Drive file chip"
      );
      globalThis.EGE.views.teacherAgent.onInput("octo/course", "ta-proj-github-url", { taInput: "projGithubRepo" });
      globalThis.EGE.views.teacherAgent.onInput("main", "ta-proj-github-branch", { taInput: "projGithubBranch" });
      clickAction(envRemoteTa, { a: "ta-remote-github-import" });
      await flushMicrotasks(8);

      envRemoteTa.emitDoc("submit", {
        target: {
          closest: (sel) => (sel && sel.includes("form") ? {
            dataset: { f: "ta-project-form" },
            querySelector: () => null
          } : null)
        },
        preventDefault() {}
      });
      await flushMicrotasks(8);
      const createCall = remoteCalls.find((c) => c.url === "/api/teacher-agent/work-projects");
      assert(
        createCall &&
        createCall.reqBody &&
        createCall.reqBody.sourceMode === "remote" &&
        createCall.reqBody.remoteConfig &&
        createCall.reqBody.remoteConfig.gdrive &&
        createCall.reqBody.remoteConfig.github &&
        createCall.reqBody.remoteConfig.github.repo === "octo/course" &&
        createCall.reqBody.files.some((f) => f.name === "Drive_Spec.txt") &&
        createCall.reqBody.files.some((f) => f.name === "README.md"),
        "expected remote project submit to persist both gdrive/github remoteConfig and imported files"
      );
    }

    // Minimal floating pill scrollbar tokens + 1.5x hover expansion + Firefox-only fallback
    {
      const baseCss = readFileText("ux-ui/styles/base.css");
      const tablesCss = readFileText("ux-ui/styles/tables.css");
      const uxMarketCss = readFileText("ux-ui/styles/marketplace.css");
      const feMarketCss = readFileText("frontend/styles/marketplace.css");
      assert(
        baseCss.includes("--sb-thumb: rgba(255, 255, 255, .32)") &&
        baseCss.includes("--sb-thumb-hover:") &&
        baseCss.includes("--sb-thumb-active:") &&
        baseCss.includes("::-webkit-scrollbar-thumb") &&
        baseCss.includes("background-clip: padding-box;") &&
        baseCss.includes("border: 4px solid transparent;") &&
        baseCss.includes("::-webkit-scrollbar-thumb:hover") &&
        baseCss.includes("border-width: 2.5px;") &&
        baseCss.includes("@supports not selector(::-webkit-scrollbar)"),
        "expected global pill scrollbar tokens, 1.5x hover expansion, and Firefox-only fallback in ux-ui/styles/base.css"
      );
      assert(
        !tablesCss.includes("scrollbar-width: thin") &&
        !uxMarketCss.includes("scrollbar-width: thin") &&
        !feMarketCss.includes("scrollbar-width: thin"),
        "expected unguarded scrollbar-width: thin to be removed so Chromium keeps ::-webkit-scrollbar active"
      );
      const mobSbIdx = baseCss.indexOf("html, body, * {\n    scrollbar-width: none !important;");
      assert(
        mobSbIdx !== -1 &&
        baseCss.lastIndexOf("@media (max-width: 899px)", mobSbIdx) !== -1 &&
        baseCss.slice(mobSbIdx, mobSbIdx + 260).includes("*::-webkit-scrollbar") &&
        baseCss.slice(mobSbIdx, mobSbIdx + 260).includes("display: none !important;"),
        "expected ux-ui/styles/base.css to hide scrollbars across all elements under @media (max-width: 899px)"
      );
    }

    // Smart thinking panel: live timer, step timeline, language badge, live diff & checklist + collapse/expand
    {
      const envTrace = installGlobals({
        host: { backend: true, demoMode: false, site: "tutor", view: "teacher-agent" },
        fetch: async (url) => ({
          ok: true,
          status: 200,
          headers: { get: () => "application/json" },
          json: async () => url === "/api/me"
            ? { ok: true, user: { id: 90, username: "ta_trace", displayName: "Иван", role: "tutor", phone: "+79142100521" }, providers: { local: true, phone: true } }
            : (url === "/api/docs"
              ? { ok: true, docs: { profile: { name: "Иван", role: "tutor", workspaceMode: "tutor" } } }
              : (url.indexOf("/api/teacher-agent/state") === 0
            ? {
                ok: true,
                scope: "demo",
                courses: [],
                schedule: [],
                materials: [],
                drafts: [],
                publications: [],
                presentations: [],
                groupMessages: [],
                traces: [],
                chatSessions: [],
                workSessions: [],
                workProjects: [],
                remoteConnections: { gdrive: { connected: false }, github: { connected: false } },
                remoteOauth: { google: false, github: false },
                config: { availableModels: [] }
              }
            : { ok: true }))
        })
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(10);

      const stMod = globalThis.EGE._ta.state;
      stMod.mainMode = "work";
      stMod.traceOpenMap = { stream: true };
      stMod.traceDiffOpenMap = { "stream:st-edit": true };
      stMod.streamMsg = {
        mode: "work",
        sessionId: "w-live",
        modelLabel: "Fable 5.2",
        statusLabel: "Изменяю query.sql…",
        startedAt: Date.now() - 18000,
        steps: [
          {
            id: "st-read",
            kind: "read",
            status: "done",
            title: "Анализ",
            target: "teacher-agent.css",
            file: "teacher-agent.css",
            ext: "css",
            lineRange: "#L10-40",
            summary: "",
            diff: [],
            added: 0,
            removed: 0
          },
          {
            id: "st-edit",
            kind: "edit",
            status: "running",
            title: "Правка",
            target: "query.sql",
            file: "query.sql",
            ext: "sql",
            lineRange: "#L5-8",
            summary: "",
            diff: [
              { t: "del", s: "SELECT * FROM users;" },
              { t: "add", s: "SELECT id, name FROM users;" }
            ],
            added: 1,
            removed: 1
          }
        ],
        checklist: [
          { id: "c1", title: "Поиск материалов", status: "done" },
          { id: "c2", title: "Обновление SQL", status: "in_progress" }
        ],
        content: ""
      };
      globalThis.EGE._ta.renderApp();
      await flushMicrotasks(3);
      const mainEl = envTrace.elements.get("main");
      const liveHtml = mainEl.innerHTML;
      assert(
        liveHtml.includes('id="ta-stream-elapsed"') &&
        !liveHtml.includes("ta-tr-progress") &&
        liveHtml.includes("teacher-agent.css") &&
        liveHtml.includes("#L10-40") &&
        liveHtml.includes("is-css") &&
        liveHtml.includes("ta-tr-diff-box") &&
        liveHtml.includes("SELECT id, name FROM users;") &&
        liveHtml.includes("ta-tr-checklist") &&
        liveHtml.includes("Обновление SQL"),
        "expected smart live streaming panel with elapsed timer, step timeline, language badge, live diff, and checklist"
      );

      stMod.streamMsg = null;
      const doneKey = "tr-done-1";
      stMod.workMessages = [
        { role: "user", content: "Обнови SQL" },
        {
          id: doneKey,
          role: "assistant",
          content: "Готово.",
          modelLabel: "Fable 5.2",
          activityTrace: {
            durationMs: 18400,
            steps: [
              {
                id: "s1",
                kind: "write",
                status: "done",
                title: "Задание",
                target: "assignment.md",
                file: "assignment.md",
                ext: "md",
                lineRange: "#L1-2",
                summary: "",
                diff: [{ t: "add", s: "# SQL JOIN" }],
                added: 1,
                removed: 0
              }
            ],
            checklist: [{ id: "c1", title: "Подготовка материалов", status: "done" }]
          }
        }
      ];
      stMod.messages = stMod.workMessages;
      globalThis.EGE._ta.renderApp();
      await flushMicrotasks(3);
      const collapsedHtml = mainEl.innerHTML;
      assert(
        collapsedHtml.includes("Выполнено за 18с") &&
        !collapsedHtml.includes("ta-tr-diff-box"),
        "expected finished assistant message trace to render collapsed summary by default"
      );
      clickAction(envTrace, { a: "ta-trace-toggle", traceKey: doneKey });
      await flushMicrotasks(2);
      assert(
        mainEl.innerHTML.includes("assignment.md") &&
        mainEl.innerHTML.includes("ta-tr-checklist"),
        "expected clicking ta-trace-toggle to expand finished trace steps and checklist"
      );
      clickAction(envTrace, { a: "ta-trace-diff-toggle", diffKey: `${doneKey}:s1` });
      await flushMicrotasks(2);
      assert(
        mainEl.innerHTML.includes("ta-tr-diff-box") &&
        mainEl.innerHTML.includes("# SQL JOIN"),
        "expected clicking ta-trace-diff-toggle to expand saved diff preview"
      );
      stMod.traceOpenMap = {};
      stMod.traceDiffOpenMap = {};
    }

    // Pally payment provider UI parity: renders "Оплата через Pally" without 54-FZ email gate and handles ?pay_status=success
    {
      let pallyTopupReq = null;
      let pallyReconcileCalls = 0;
      const ssMap = { "vektor:last_payment_intent": "pi-pally-saved-1" };
      const envPally = installGlobals({
        host: { backend: true, demoMode: false, site: "tutor", view: "tutor-payouts" },
        search: "?pay_status=success",
        fetch: async (url, opts) => {
          const j = (body) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => body });
          if (url === "/api/me") {
            return j({
              user: { id: 77, username: "pl_tut", role: "tutor", displayName: "Анна П." },
              demoMode: false,
              payments: { provider: "pally", enabled: true, pallyEnabled: true, yookassaEnabled: false, receiptEnabled: false },
              payouts: { provider: "pally", pallyEnabled: true, yookassaEnabled: false, autoDispatch: true }
            });
          }
          if (url === "/api/payments/intents/pi-pally-saved-1") {
            pallyReconcileCalls += 1;
            return j({
              ok: true,
              intent: { id: "pi-pally-saved-1", provider: "pally", planId: "tutor_deposit", amountRub: 1000, status: "succeeded" },
              tutorSummary: { tutorId: "tut-77", availableRub: 1000, escrowRub: 0, totalEarnedRub: 0, lessonsCount: 0 }
            });
          }
          if (url === "/api/payments/topup") {
            pallyTopupReq = JSON.parse(opts.body);
            return j({
              ok: true,
              mode: "redirect",
              provider: "pally",
              intent: { id: "pi-pally-new-2", status: "pending" },
              confirmationUrl: "https://pally.info/transfer/3P1pNew"
            });
          }
          if (url === "/api/tutor/payouts/summary") {
            return j({ ok: true, summary: { tutorId: "tut-77", availableRub: 1000, escrowRub: 0, totalEarnedRub: 0, lessonsCount: 0 }, payouts: [] });
          }
          if (url.indexOf("/api/docs") === 0) return j({ ok: true, docs: {} });
          return j({ ok: true });
        }
      });
      Object.defineProperty(globalThis, "sessionStorage", {
        value: {
          getItem(k) { return Object.prototype.hasOwnProperty.call(ssMap, k) ? ssMap[k] : null; },
          setItem(k, v) { ssMap[k] = String(v); },
          removeItem(k) { delete ssMap[k]; }
        },
        configurable: true,
        writable: true
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      assert(pallyReconcileCalls >= 1, "expected checkPaymentReturn to reconcile saved Pally intent on ?pay_status=success");

      clickAction(envPally, { a: "bal-open", mode: "tutor" });
      await flushMicrotasks(4);
      const pallyModalHtml = envPally.elements.get("modal-root").innerHTML;
      assert(
        pallyModalHtml.includes("Оплата через Pally") &&
        !pallyModalHtml.includes("Оплата через ЮKassa") &&
        !pallyModalHtml.includes('id="bal-receipt-email"'),
        "expected Pally provider modal label without YooKassa 54-FZ email input"
      );
      envPally.emitDoc("submit", {
        target: {
          closest: (sel) => (sel && sel.includes("form") ? {
            dataset: { f: "bal-custom" },
            elements: { amount: { value: "1000" } }
          } : null)
        },
        preventDefault() {}
      });
      await flushMicrotasks(8);
      assert(pallyTopupReq && pallyTopupReq.amount === 1000 && pallyTopupReq.method === "sbp", "expected Pally modal submit to call /api/payments/topup");
      assert(ssMap["vektor:last_payment_intent"] === "pi-pally-new-2", "expected startServerTopup to store intent id before redirect");
      delete globalThis.sessionStorage;

      // Проверка форматирования даты подписки ИИ (до DD.MM.YYYY) и уведомления за 1 день до окончания
      const taMod = globalThis.EGE.views && globalThis.EGE.views.teacherAgent;
      assert(taMod && typeof taMod.formatSubExpiresDate === "function", "expected teacherAgent.formatSubExpiresDate helper");
      assert(
        taMod.formatSubExpiresDate("2026-12-30T15:00:00+00:00") === "30.12.2026",
        "expected formatSubExpiresDate to format ISO date as DD.MM.YYYY"
      );
      const tenDaysMs = 10 * 24 * 60 * 60 * 1000;
      const twelveHoursMs = 12 * 60 * 60 * 1000;
      const baseNow = Date.parse("2026-12-29T12:00:00Z");
      try { envPally.ls.removeItem("vektor-ege:ta-sub-exp-notified"); } catch (e) { /* игнор */ }
      const notifCountBefore = Number(envPally.elements.get("top-notifs-cnt").textContent) || 0;
      const sent10d = taMod.checkSubscriptionExpiryNotice(
        { ownerId: "u-exp-test", planId: "max", planName: "Максимум", expiresAt: new Date(baseNow + tenDaysMs).toISOString() },
        baseNow
      );
      assert(sent10d === false, "expected no expiry reminder notification 10 days before expiration");
      const expIso1d = new Date(baseNow + twelveHoursMs).toISOString();
      const sent1d = taMod.checkSubscriptionExpiryNotice(
        { ownerId: "u-exp-test", planId: "max", planName: "Максимум", expiresAt: expIso1d },
        baseNow
      );
      await flushMicrotasks(2);
      const notifCountAfter = Number(envPally.elements.get("top-notifs-cnt").textContent) || 0;
      const toastHtmlExp = envPally.elements.get("toast").innerHTML;
      assert(
        sent1d === true &&
        notifCountAfter === notifCountBefore + 1 &&
        toastHtmlExp.includes("Пора продлить подписку") &&
        toastHtmlExp.includes("до 30.12.2026"),
        "expected expiry reminder notification 1 day before expiration with DD.MM.YYYY date"
      );
      const sentDup = taMod.checkSubscriptionExpiryNotice(
        { ownerId: "u-exp-test", planId: "max", planName: "Максимум", expiresAt: expIso1d },
        baseNow + 60000
      );
      assert(sentDup === false, "expected expiry reminder notification to deduplicate per expiry cycle");
      try { envPally.ls.removeItem("vektor-ege:ta-sub-exp-notified"); } catch (e) { /* игнор */ }

      const disabledCfgSent = taMod.checkSubscriptionExpiryNotice(
        { ownerId: "u-exp-test2", planId: "pro", planName: "Про", priceRub: 1990, expiresAt: expIso1d },
        baseNow,
        { enabled: false, leadHours: 24, titleTemplate: "Откл", bodyTemplate: "Откл" }
      );
      assert(disabledCfgSent === false, "expected custom expiryNotice enabled:false to suppress notification");
      const customCfgSent = taMod.checkSubscriptionExpiryNotice(
        { ownerId: "u-exp-test3", planId: "pro", planName: "Про", priceRub: 1990, expiresAt: expIso1d },
        baseNow,
        { enabled: true, leadHours: 36, titleTemplate: "Осталось мало: {plan}", bodyTemplate: "Продлите до {expiresAt} ({price})" }
      );
      await flushMicrotasks(2);
      const customToastHtml = envPally.elements.get("toast").innerHTML;
      assert(
        customCfgSent === true &&
        customToastHtml.includes("Осталось мало: Про") &&
        customToastHtml.includes("Продлите до 30.12.2026") &&
        customToastHtml.includes("1"),
        "expected custom expiryNotice config to format titleTemplate and bodyTemplate placeholders"
      );
      try { envPally.ls.removeItem("vektor-ege:ta-sub-exp-notified"); } catch (e) { /* игнор */ }

      // Проверка UI-модуля серверных cron-расписаний и фоновых задач (teacher-agent-auto.js)
      const taInternal = globalThis.EGE._ta;
      assert(taInternal && typeof taInternal.renderAutoTriggerBtnHTML === "function" && typeof taInternal.renderAutoModalHTML === "function", "expected teacher-agent-auto helpers registered on EGE._ta");
      taInternal.state.automations = {
        schedules: [
          {
            id: "sched-smoke-1",
            title: "Утренний дайджест ИС-21",
            prompt: "Собери пары дня и долги",
            scheduleKind: "cron",
            cronExpr: "30 8 * * 1-5",
            cronHuman: "По будням в 08:30",
            tzName: "Asia/Yakutsk",
            active: true,
            runCount: 2,
            nextRunAt: "2026-12-07T00:00:00Z"
          }
        ],
        jobs: [
          {
            id: "job-smoke-1",
            title: "Проверка 10 работ",
            prompt: "Проверить SQL JOIN",
            kind: "manual",
            status: "completed",
            sessionId: "work-smoke-1",
            progressLabel: "Готово",
            outputPreview: "Проверено 10 работ.",
            durationMs: 2400,
            createdAt: "2026-12-02T08:00:00Z",
            finishedAt: "2026-12-02T08:00:03Z"
          }
        ],
        summary: { activeSchedules: 1, totalSchedules: 1, runningJobs: 0, completedJobs: 1, failedJobs: 0, totalJobs: 1 }
      };
      // В режиме «Чат» Ресурсы и Автоматизация скрыты и не открываются
      taInternal.state.mainMode = "chat";
      assert(taInternal.renderAutoTriggerBtnHTML() === "", "expected Автоматизация button hidden in Чат mode");
      assert(taInternal.renderAutoChatCtaHTML({ automationsChanged: true }) === "", "expected Автоматизация chat CTA hidden in Чат mode");
      clickAction(envPally, { a: "ta-auto-open" });
      assert(taInternal.state.autoModalOpen === false, "expected ta-auto-open ignored in Чат mode");

      taInternal.state.mainMode = "work";
      const trigHtml = taInternal.renderAutoTriggerBtnHTML();
      assert(trigHtml.includes('id="ta-auto-toggle"') && trigHtml.includes("Автоматизация"), "expected #ta-auto-toggle button markup in Работа mode");
      assert(taInternal.renderAutoChatCtaHTML({ automationsChanged: true }).includes("ta-auto-chat-cta"), "expected Автоматизация chat CTA rendered in Работа mode");
      taInternal.state.autoModalOpen = true;
      taInternal.state.autoTab = "schedules";
      const modalSchedHtml = taInternal.renderAutoModalHTML();
      assert(
        modalSchedHtml.includes('id="ta-auto-modal"') &&
        modalSchedHtml.includes("Утренний дайджест ИС-21") &&
        modalSchedHtml.includes("По будням в 08:30"),
        "expected Automations modal schedules tab to render schedule card"
      );
      taInternal.state.autoTab = "jobs";
      const modalJobsHtml = taInternal.renderAutoModalHTML();
      assert(
        modalJobsHtml.includes('id="ta-auto-job-form"') &&
        modalJobsHtml.includes("Проверка 10 работ") &&
        modalJobsHtml.includes("Открыть в чате"),
        "expected Automations modal jobs tab to render launch form and job card"
      );
      taInternal.state.autoModalOpen = false;

      // Проверка UI-проводника MCP Resources (teacher-agent-resources.js)
      assert(typeof taInternal.renderResTriggerBtnHTML === "function" && typeof taInternal.renderResModalHTML === "function", "expected teacher-agent-resources helpers registered on EGE._ta");
      taInternal.state.mcpResources = {
        resources: [
          { uri: "vektor://courses/db", name: "Курс: Базы данных", description: "Модули и шаги курса", mimeType: "text/markdown", category: "courses", badge: "VK-DEMO01" },
          { uri: "vektor://schedule/all", name: "Полное расписание (JSON)", description: "Все пары", mimeType: "application/json", category: "schedule", badge: "JSON" }
        ],
        templates: [
          { uriTemplate: "vektor://courses/{course_id}", name: "Программа и структура курса", description: "Шаблон курса", mimeType: "text/markdown", category: "courses" }
        ],
        categories: [
          { id: "courses", label: "Курсы и материалы" },
          { id: "schedule", label: "Расписание" }
        ]
      };
      taInternal.state.resSelectedUri = "vektor://courses/db";
      taInternal.state.resContentCache = {
        "vektor://courses/db": { uri: "vektor://courses/db", mimeType: "text/markdown", text: "# Курс: Базы данных\n\n- SQL JOIN", meta: { title: "Курс: Базы данных", chars: 32, lines: 3 } }
      };
      taInternal.state.mainMode = "chat";
      assert(taInternal.renderResTriggerBtnHTML() === "", "expected Ресурсы button hidden in Чат mode");
      clickAction(envPally, { a: "ta-res-open" });
      assert(taInternal.state.resModalOpen === false, "expected ta-res-open ignored in Чат mode");

      taInternal.state.mainMode = "work";
      const resBtnHtml = taInternal.renderResTriggerBtnHTML();
      assert(resBtnHtml.includes('id="ta-res-toggle"') && resBtnHtml.includes("Ресурсы"), "expected #ta-res-toggle button markup in Работа mode");
      taInternal.state.resModalOpen = true;
      const resModalHtml = taInternal.renderResModalHTML();
      assert(
        resModalHtml.includes('id="ta-res-modal"') &&
        resModalHtml.includes("vektor://courses/db") &&
        resModalHtml.includes("Курс: Базы данных") &&
        resModalHtml.includes('id="ta-res-insert-btn"'),
        "expected MCP Resources explorer modal to render directory and reader pane"
      );
      taInternal.state.resShowTemplates = true;
      const resTplHtml = taInternal.renderResModalHTML();
      assert(resTplHtml.includes("vektor://courses/{course_id}"), "expected URI templates grid when resShowTemplates=true");
      taInternal.state.resShowTemplates = false;
      taInternal.state.autoModalOpen = true;
      clickAction(envPally, { a: "ta-main-mode", mode: "chat" });
      assert(
        taInternal.state.mainMode === "chat" &&
        taInternal.state.resModalOpen === false &&
        taInternal.state.autoModalOpen === false,
        "expected switching from Работа back to Чат to auto-close Ресурсы and Автоматизация modals"
      );

      // Проверка UI модалки «Мои файлы» (teacher-agent-files.js)
      const indexHtmlTxt = readFileText("frontend/index.html");
      assert(
        indexHtmlTxt.includes("styles/teacher-agent-files.css") &&
        indexHtmlTxt.includes("views/teacher-agent-files.js"),
        "expected teacher-agent-files CSS and JS included in frontend/index.html"
      );
      assert(
        typeof taInternal.renderFilesTriggerBtnHTML === "function" &&
        typeof taInternal.renderFilesModalHTML === "function" &&
        typeof taInternal.registerFilesActions === "function",
        "expected teacher-agent-files helpers registered on EGE._ta"
      );
      taInternal.state.data.artifactsCount = 2;
      taInternal.state.mainMode = "chat";
      const filesBtnChatHtml = taInternal.renderFilesTriggerBtnHTML();
      taInternal.state.mainMode = "work";
      const filesBtnWorkHtml = taInternal.renderFilesTriggerBtnHTML();
      assert(
        filesBtnChatHtml.includes('id="ta-files-toggle"') &&
        filesBtnChatHtml.includes("Файлы") &&
        filesBtnChatHtml.includes("ta-files-nav-badge") &&
        filesBtnWorkHtml.includes('id="ta-files-toggle"'),
        "expected Файлы trigger button rendered in both Чат and Работа modes"
      );
      taInternal.state.filesLoaded = true;
      taInternal.state.filesModalOpen = true;
      taInternal.state.filesStorageDriver = "s3";
      taInternal.state.filesRetentionDays = 30;
      taInternal.state.filesItems = [
        {
          id: "pdf-smoke1",
          kind: "pdf",
          title: "Конспект по параметрам",
          subtitle: "Алгебра ЕГЭ",
          filename: "params.pdf",
          ext: "pdf",
          sizeBytes: 151552,
          pageCount: 4,
          slideCount: 0,
          createdAt: "2026-12-01T10:00:00Z",
          expiresAt: "2026-12-31T10:00:00Z",
          daysLeft: 28,
          expired: false,
          previewable: true,
          downloadUrl: "/api/teacher-agent/pdfs/pdf-smoke1/download",
          previewManifestUrl: "/api/teacher-agent/pdfs/pdf-smoke1/preview"
        }
      ];
      taInternal.state.filesCounts = { all: 1, pdf: 1, presentation: 0, file: 0 };
      const filesModalHtml = taInternal.renderFilesModalHTML();
      assert(
        filesModalHtml.includes('id="ta-files-modal"') &&
        filesModalHtml.includes("Мои файлы") &&
        filesModalHtml.includes("Конспект по параметрам") &&
        filesModalHtml.includes("в S3 30 дней") &&
        filesModalHtml.includes("/api/teacher-agent/pdfs/pdf-smoke1/download"),
        "expected Мои файлы modal to render artifact row with S3 30-day retention and download link"
      );
      taInternal.state.filesItems = [];
      taInternal.state.filesCounts = { all: 0, pdf: 0, presentation: 0, file: 0 };
      const filesEmptyHtml = taInternal.renderFilesModalHTML();
      assert(
        filesEmptyHtml.includes("Сохранённых ИИ-файлов пока нет"),
        "expected empty state message inside Мои файлы modal"
      );
      taInternal.state.filesModalOpen = false;
      taInternal.state.filesLoaded = false;
    }

    // 19. Проверка /admin (отдельная авторизация + админ-разделы + ИИ + Общение + Календарь + баланс)
    {
      const adminQuotaPosts = [];
      const adminPricingPosts = [];
      const adminCbrRefreshes = [];
      const adminPlanLimitPosts = [];
      const adminModelPricePosts = [];
      const mkAdminFetch = (authed) => async (url, opts) => {
        if (url === "/api/admin/pricing-settings/refresh-cbr" && opts && opts.method === "POST") {
          adminCbrRefreshes.push(true);
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              refreshed: true,
              pricingSettings: {
                discountPct: 50,
                discountMultiplier: 2,
                usdRubRate: 84.5,
                defaultUsdRubRate: 95,
                rateMode: "cbr",
                rateSource: "cbr",
                cbrUsdRubRate: 84.5,
                cbrRateDate: "04.12.2026",
                isCustom: true
              },
              usdRubRate: 84.5,
              modelPrices: [
                { modelId: "gigachat3", name: "GigaChat 3", provider: "Сбер", requiredPlan: "free", requiredPlanName: "Бесплатный", priceCurrency: "usd", inputRub: 0, cacheReadRub: 0, outputRub: 0, defaultInputRub: 0, defaultCacheReadRub: 0, defaultOutputRub: 0, inputUsd: 0, cacheReadUsd: 0, outputUsd: 0, defaultInputUsd: 0, defaultCacheReadUsd: 0, defaultOutputUsd: 0, isCustom: false },
                { modelId: "claude-sonnet-5-5", name: "Claude Sonnet 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 169, cacheReadRub: 8.45, outputRub: 845, defaultInputRub: 169, defaultCacheReadRub: 8.45, defaultOutputRub: 845, inputUsd: 2, cacheReadUsd: 0.1, outputUsd: 10, defaultInputUsd: 2, defaultCacheReadUsd: 0.1, defaultOutputUsd: 10, isCustom: false },
                { modelId: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 422.5, cacheReadRub: 16.9, outputRub: 1690, defaultInputRub: 338, defaultCacheReadRub: 16.9, defaultOutputRub: 1690, inputUsd: 5, cacheReadUsd: 0.2, outputUsd: 20, defaultInputUsd: 4, defaultCacheReadUsd: 0.2, defaultOutputUsd: 20, isCustom: true },
                { modelId: "claude-fable-5-2", name: "Claude Fable 5.2", provider: "Anthropic", requiredPlan: "pro", requiredPlanName: "Про", priceCurrency: "usd", inputRub: 676, cacheReadRub: 16.9, outputRub: 3380, defaultInputRub: 676, defaultCacheReadRub: 16.9, defaultOutputRub: 3380, inputUsd: 8, cacheReadUsd: 0.2, outputUsd: 40, defaultInputUsd: 8, defaultCacheReadUsd: 0.2, defaultOutputUsd: 40, isCustom: false }
              ]
            })
          };
        }
        if (url === "/api/admin/pricing-settings" && opts && opts.method === "POST") {
          const bodyObj = opts && typeof opts.body === "string" ? JSON.parse(opts.body) : {};
          adminPricingPosts.push(bodyObj);
          const disc = Number(bodyObj.discountPct || 0);
          const mult = disc > 0 ? Math.round((1 / (1 - disc / 100)) * 10000) / 10000 : 1;
          const mode = bodyObj.rateMode === "manual" ? "manual" : "cbr";
          const rate = mode === "manual" ? Number(bodyObj.usdRubRate || 83.0426) : 83.0426;
          const mkPlan = (planId, name, priceRub, priceFormatted, quotaMultiplier, has5h, wPct, p5) => {
            const base = Math.round((priceRub / 4) * 100) / 100;
            const dNorm = Math.round(base * mult * 100) / 100;
            const l7 = Math.round(dNorm * (wPct / 100) * 100) / 100;
            const l5 = has5h ? Math.round(l7 * (p5 / 100) * 100) / 100 : 0;
            return {
              planId, name, priceRub, priceFormatted, quotaMultiplier,
              has5hLimit: has5h, weeklyUsagePct: wPct, window5hPct: p5,
              baseWeeklyNormRub: base, discountedWeeklyNormRub: dNorm,
              limit5hRub: l5, limit7dRub: l7,
              limit5hUsd: rate > 0 ? Math.round((l5 / rate) * 100) / 100 : 0,
              limit7dUsd: rate > 0 ? Math.round((l7 / rate) * 100) / 100 : 0,
              usePercentMode: true, isCustom: false,
              defaults: { limit5hRub: has5h ? Math.round(base * (p5 / 100) * 100) / 100 : 0, limit7dRub: base }
            };
          };
          const updPlans = [
            mkPlan("free", "Бесплатный", 0, "0 ₽", "1×", false, 0, 0),
            mkPlan("start", "Старт", 490, "490 ₽", "1×", true, 100, 20),
            mkPlan("pro", "Про", 1990, "1 990 ₽", "5×", true, 100, 20),
            mkPlan("ultra", "Максимум", 9900, "9 900 ₽", "25×", false, 100, 0)
          ];
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              pricingSettings: { discountPct: disc, discountMultiplier: mult, usdRubRate: rate, defaultUsdRubRate: 95, rateMode: mode, rateSource: mode === "manual" ? "manual" : "cbr", cbrUsdRubRate: 83.0426, cbrRateDate: "03.12.2026", isCustom: disc !== 0 || mode === "manual" },
              usdRubRate: rate,
              items: updPlans,
              planLimits: updPlans
            })
          };
        }
        if (typeof url === "string" && url.startsWith("/api/admin/model-prices/") && !url.endsWith("/reset") && opts && opts.method === "POST") {
          const bodyObj = opts && typeof opts.body === "string" ? JSON.parse(opts.body) : {};
          adminModelPricePosts.push({ url, body: bodyObj });
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              usdRubRate: 83.0426,
              items: [
                { modelId: "gigachat3", name: "GigaChat 3", provider: "Сбер", requiredPlan: "free", requiredPlanName: "Бесплатный", priceCurrency: "usd", inputRub: 0, cacheReadRub: 0, outputRub: 0, defaultInputRub: 0, defaultCacheReadRub: 0, defaultOutputRub: 0, inputUsd: 0, cacheReadUsd: 0, outputUsd: 0, defaultInputUsd: 0, defaultCacheReadUsd: 0, defaultOutputUsd: 0, isCustom: false },
                { modelId: "claude-sonnet-5-5", name: "Claude Sonnet 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 166.09, cacheReadRub: 8.3, outputRub: 830.43, defaultInputRub: 166.09, defaultCacheReadRub: 8.3, defaultOutputRub: 830.43, inputUsd: 2, cacheReadUsd: 0.1, outputUsd: 10, defaultInputUsd: 2, defaultCacheReadUsd: 0.1, defaultOutputUsd: 10, isCustom: false },
                { modelId: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: Math.round((Number(bodyObj.inputUsd) || 4) * 83.0426 * 100) / 100, cacheReadRub: 16.61, outputRub: 1660.85, defaultInputRub: 332.17, defaultCacheReadRub: 16.61, defaultOutputRub: 1660.85, inputUsd: Number(bodyObj.inputUsd || 4), cacheReadUsd: Number(bodyObj.cacheReadUsd || 0.2), outputUsd: Number(bodyObj.outputUsd || 20), defaultInputUsd: 4, defaultCacheReadUsd: 0.2, defaultOutputUsd: 20, isCustom: true },
                { modelId: "claude-fable-5-2", name: "Claude Fable 5.2", provider: "Anthropic", requiredPlan: "pro", requiredPlanName: "Про", priceCurrency: "usd", inputRub: 664.34, cacheReadRub: 16.61, outputRub: 3321.7, defaultInputRub: 664.34, defaultCacheReadRub: 16.61, defaultOutputRub: 3321.7, inputUsd: 8, cacheReadUsd: 0.2, outputUsd: 40, defaultInputUsd: 8, defaultCacheReadUsd: 0.2, defaultOutputUsd: 40, isCustom: false }
              ]
            })
          };
        }
        if (typeof url === "string" && url.startsWith("/api/admin/plan-limits/") && !url.endsWith("/reset") && opts && opts.method === "POST") {
          const planId = url.split("/").pop();
          const bodyObj = opts && typeof opts.body === "string" ? JSON.parse(opts.body) : {};
          adminPlanLimitPosts.push({ planId, body: bodyObj });
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              items: [
                { planId: "free", name: "Бесплатный", priceRub: 0, priceFormatted: "0 ₽", quotaMultiplier: "1×", has5hLimit: false, weeklyUsagePct: 0, window5hPct: 0, baseWeeklyNormRub: 0, defaultBaseWeeklyNormRub: 0, discountedWeeklyNormRub: 0, limit5hRub: 0, limit7dRub: 0, limit5hUsd: 0, limit7dUsd: 0, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 0, limit7dRub: 0 } },
                { planId: "start", name: "Старт", priceRub: 490, priceFormatted: "490 ₽", quotaMultiplier: "1×", has5hLimit: true, weeklyUsagePct: 100, window5hPct: 20, baseWeeklyNormRub: 122.5, defaultBaseWeeklyNormRub: 122.5, discountedWeeklyNormRub: 122.5, limit5hRub: 24.5, limit7dRub: 122.5, limit5hUsd: 0.26, limit7dUsd: 1.29, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 24.5, limit7dRub: 122.5 } },
                { planId: "pro", name: "Про", priceRub: 1990, priceFormatted: "1 990 ₽", quotaMultiplier: "5×", has5hLimit: !!bodyObj.has5hLimit, weeklyUsagePct: Number(bodyObj.weeklyUsagePct || 100), window5hPct: Number(bodyObj.window5hPct || 20), baseWeeklyNormRub: Number(bodyObj.baseWeeklyNormRub || 497.5), defaultBaseWeeklyNormRub: 497.5, discountedWeeklyNormRub: Number(bodyObj.baseWeeklyNormRub || 497.5) * 2, limit5hRub: 192, limit7dRub: 960, limit5hUsd: 2.31, limit7dUsd: 11.56, usePercentMode: true, isCustom: true, defaults: { limit5hRub: 99.5, limit7dRub: 497.5 } },
                { planId: "ultra", name: "Максимум", priceRub: 9900, priceFormatted: "9 900 ₽", quotaMultiplier: "25×", has5hLimit: false, weeklyUsagePct: 100, window5hPct: 0, baseWeeklyNormRub: 2475, defaultBaseWeeklyNormRub: 2475, discountedWeeklyNormRub: 2475, limit5hRub: 0, limit7dRub: 2475, limit5hUsd: 0, limit7dUsd: 26.05, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 0, limit7dRub: 2475 } }
              ]
            })
          };
        }
        if (typeof url === "string" && url.includes("/api/admin/users/") && url.endsWith("/ai-quota")) {
          const bodyObj = opts && typeof opts.body === "string" ? JSON.parse(opts.body) : {};
          adminQuotaPosts.push({ url, body: bodyObj });
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              granted: bodyObj.addBudgetRub ? { delta5hRub: 86.96, delta7dRub: Number(bodyObj.addBudgetRub) } : undefined,
              aiQuota: { has5hLimit: true, limit5hRub: 166.96, limit7dRub: 960, used5hRub: 0, used7dRub: 0, remaining5hRub: 166.96, remaining7dRub: 960, remaining5hPct: 100, remaining7dPct: 100 }
            })
          };
        }
        if (url === "/api/admin/auth/status") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => authed
              ? {
                  ok: true,
                  authenticated: true,
                  authMode: "admin_session",
                  phone: "+79991234567",
                  user: { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin", authProvider: "telegram" },
                  botEnabled: true,
                  botUsername: "vektor_ege_bot",
                  demoMode: true
                }
              : {
                  ok: true,
                  authenticated: false,
                  authMode: null,
                  phone: "",
                  user: null,
                  botEnabled: true,
                  botUsername: "vektor_ege_bot",
                  demoMode: true
                }
          };
        }
        if (url === "/api/admin/users?limit=300" || url === "/api/admin/users?limit=200") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              users: [
                {
                  id: 1,
                  username: "adm",
                  displayName: "Алексей Админ",
                  role: "admin",
                  roles: ["admin", "ai-user"],
                  isAdmin: true,
                  subscription: { planId: "ultra", planName: "Максимум", priceRub: 9900, status: "active" },
                  aiQuota: {
                    has5hLimit: false,
                    limit5hRub: 0,
                    used5hRub: 0,
                    remaining5hRub: 0,
                    remaining5hPct: 100,
                    limit7dRub: 11500,
                    used7dRub: 500,
                    remaining7dRub: 11000,
                    remaining7dPct: 96,
                    resetIn7dSec: 7200,
                    defaultHas5hLimit: false,
                    defaultLimit5hRub: 0,
                    defaultLimit7dRub: 11500,
                    isCustomQuota: false
                  },
                  wallet: { balanceRub: 2500, frozenRub: 0 },
                  authProvider: "telegram",
                  phoneDigits: "79142764960",
                  phone: "+7 (914) 276-49-60",
                  email: "admin@vektorpro.tech",
                  linked: {
                    google: { connected: false, email: "" },
                    github: { connected: true, handle: "alex-dev", email: "" },
                    telegram: { connected: true, username: "@alex_adm", chatId: "1" }
                  },
                  blacklisted: false,
                  verified: true,
                  bumped: true,
                  bumpedUntil: "2026-12-10T14:59:59Z",
                  createdAt: "2026-11-30T10:00:00Z"
                },
                {
                  id: 2,
                  username: "u_99",
                  displayName: "Анна ИИ",
                  role: "ai-user",
                  roles: ["ai-user"],
                  isAdmin: false,
                  subscription: { planId: "start", planName: "Старт", priceRub: 490, status: "active" },
                  aiQuota: {
                    has5hLimit: true,
                    limit5hRub: 80,
                    used5hRub: 32,
                    remaining5hRub: 48,
                    remaining5hPct: 60,
                    resetIn5hSec: 5400,
                    limit7dRub: 460,
                    used7dRub: 32,
                    remaining7dRub: 428,
                    remaining7dPct: 93,
                    resetIn7dSec: 5400,
                    defaultHas5hLimit: true,
                    defaultLimit5hRub: 80,
                    defaultLimit7dRub: 460,
                    isCustomQuota: true
                  },
                  wallet: { balanceRub: 0, frozenRub: 0 },
                  authProvider: "phone",
                  phoneDigits: "79140002233",
                  phone: "+7 (914) 000-22-33",
                  email: "",
                  linked: {
                    google: { connected: true, email: "anna@gmail.com" },
                    github: { connected: false, handle: "", email: "" },
                    telegram: { connected: false, username: "", chatId: "" }
                  },
                  blacklisted: false,
                  verified: false,
                  bumped: false,
                  bumpedUntil: null,
                  createdAt: "2026-12-01T08:00:00Z"
                },
                {
                  id: 3,
                  username: "u_free",
                  displayName: "Free Тест",
                  role: "student",
                  roles: ["student"],
                  isAdmin: false,
                  subscription: { planId: "free", planName: "Бесплатный", priceRub: 0, status: "active" },
                  aiQuota: {
                    has5hLimit: false,
                    limit5hRub: 0,
                    used5hRub: 0,
                    remaining5hRub: 0,
                    remaining5hPct: 100,
                    limit7dRub: 0,
                    used7dRub: 0,
                    remaining7dRub: 0,
                    remaining7dPct: 100,
                    defaultHas5hLimit: false,
                    defaultLimit5hRub: 0,
                    defaultLimit7dRub: 0,
                    isCustomQuota: false
                  },
                  wallet: { balanceRub: 0, frozenRub: 0 },
                  authProvider: "phone",
                  phoneDigits: "79140009988",
                  phone: "+7 (914) 000-99-88",
                  email: "",
                  linked: {
                    google: { connected: false, email: "" },
                    github: { connected: false, handle: "", email: "" },
                    telegram: { connected: false, username: "", chatId: "" }
                  },
                  blacklisted: false,
                  verified: false,
                  bumped: false,
                  bumpedUntil: null,
                  createdAt: "2026-12-01T09:00:00Z"
                }
              ]
            })
          };
        }
        if (url === "/api/admin/whitelist") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              items: [{ phoneDigits: "79142764960", phone: "+7 (914) 276-49-60", label: "Владелец", addedBy: "seed", createdAt: "2026-12-01T08:00:00Z" }],
              envPhones: []
            })
          };
        }
        if (url === "/api/admin/blacklist?limit=300") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              items: [{ id: "bl-1", userId: null, phoneDigits: "79990001122", phone: "+7 (999) 000-11-22", displayName: "Спамер", reason: "Нарушение", addedBy: "+79142764960", createdAt: "2026-12-01T09:00:00Z" }]
            })
          };
        }
        if (url === "/api/admin/ops") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({ ok: true, payments: {}, monitoring: {}, security: {}, otpDelivery: {}, backups: {} })
          };
        }
        if (url.startsWith("/api/admin/ai-analytics")) {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              window: "24h",
              modelFilter: "all",
              usdRubRate: 95,
              summary: {
                totalCalls: 420,
                successCalls: 416,
                errorCalls: 4,
                rateLimitedCalls: 2,
                successRatePct: 99.05,
                totalCostUsd: 18.4,
                totalCostRub: 1748.0,
                totalTokens: 2450000,
                inputTokens: 900000,
                cacheReadTokens: 1200000,
                cacheWriteTokens: 50000,
                outputTokens: 300000,
                cacheHitPct: 55.8,
                avgRpm: 0.29,
                peakRpm: 14,
                avgTpm: 1701.4,
                avgTokensPerCall: 5833,
                avgLatencySec: 2.34,
                p95LatencySec: 5.1,
                throughputTps: 64.2
              },
              dailyBurn: {
                avgDailyCostUsd: 18.4,
                avgDailyCostRub: 1748.0,
                ewmaDailyCostUsd: 19.1,
                ewmaDailyCostRub: 1814.5,
                todayCostUsd: 12.1,
                todayCostRub: 1149.5,
                todayProjectedCostUsd: 19.5,
                todayProjectedCostRub: 1852.5,
                todayVsAvgPct: -34.2,
                projectedMonthlyUsd: 573.0,
                projectedMonthlyRub: 54435.0,
                avgDailyTokens: 2450000,
                avgDailyCalls: 420,
                activeDays: 1,
                spanDays: 1,
                cacheSavedUsd: 8.2,
                cacheSavedRub: 779.0
              },
              performanceByModel: [
                {
                  model: "claude-sonnet-5-5",
                  color: "#0070ff",
                  calls: 250,
                  successCalls: 248,
                  errorCalls: 2,
                  rateLimitedCalls: 1,
                  successRatePct: 99.2,
                  avgLatencySec: 2.8,
                  throughputTps: 58.0,
                  totalTokens: 1600000,
                  costUsd: 14.2,
                  costRub: 1349.0,
                  avgDailyCostUsd: 14.2,
                  avgDailyCostRub: 1349.0,
                  sharePct: 59.5,
                  keysTotal: 2,
                  keysAvailable: 2,
                  lowStock: false
                },
                {
                  model: "gemini-3.6-flash",
                  color: "#f97316",
                  calls: 170,
                  successCalls: 168,
                  errorCalls: 2,
                  rateLimitedCalls: 1,
                  successRatePct: 98.8,
                  avgLatencySec: 1.6,
                  throughputTps: 76.5,
                  totalTokens: 850000,
                  costUsd: 4.2,
                  costRub: 399.0,
                  avgDailyCostUsd: 4.2,
                  avgDailyCostRub: 399.0,
                  sharePct: 40.5,
                  keysTotal: 3,
                  keysAvailable: 2,
                  lowStock: false
                }
              ],
              timeSeries: {
                bucketUnit: "hour",
                models: [
                  { id: "claude-sonnet-5-5", color: "#0070ff" },
                  { id: "gemini-3.6-flash", color: "#f97316" }
                ],
                buckets: [
                  {
                    ts: "2026-12-01T10:00:00+09:00",
                    label: "10:00",
                    totalCalls: 180,
                    totalTokens: 1050000,
                    totalCostUsd: 8.1,
                    totalCostRub: 769.5,
                    byModel: {
                      "claude-sonnet-5-5": { calls: 110, tokens: 700000, costUsd: 6.2, costRub: 589.0 },
                      "gemini-3.6-flash": { calls: 70, tokens: 350000, costUsd: 1.9, costRub: 180.5 }
                    }
                  },
                  {
                    ts: "2026-12-01T11:00:00+09:00",
                    label: "11:00",
                    totalCalls: 240,
                    totalTokens: 1400000,
                    totalCostUsd: 10.3,
                    totalCostRub: 978.5,
                    byModel: {
                      "claude-sonnet-5-5": { calls: 140, tokens: 900000, costUsd: 8.0, costRub: 760.0 },
                      "gemini-3.6-flash": { calls: 100, tokens: 500000, costUsd: 2.3, costRub: 218.5 }
                    }
                  }
                ]
              },
              userAnalytics: [
                {
                  ownerId: "user-2",
                  userId: 2,
                  displayName: "Анна ИИ",
                  username: "u_99",
                  phone: "+7 (914) 000-22-33",
                  planId: "start",
                  planName: "Старт",
                  planPriceRub: 490,
                  calls: 310,
                  totalTokens: 1800000,
                  cacheHitPct: 60.0,
                  costUsd: 12.0,
                  costRub: 1140.0,
                  avgDailyCostRub: 1140.0,
                  marginRub: -650.0,
                  topModel: "claude-sonnet-5-5",
                  lastActiveAt: "2026-12-01T11:00:00Z",
                  quota: {
                    has5hLimit: true,
                    used5hRub: 190,
                    limit5hRub: 400,
                    remaining5hRub: 210,
                    remaining5hPct: 52,
                    used7dRub: 1140,
                    limit7dRub: 2300,
                    remaining7dRub: 1160,
                    remaining7dPct: 50,
                    resetIn5hSec: 3600,
                    isCustomQuota: false,
                    exceeded: false
                  }
                }
              ],
              smartKeyCapacity: {
                totalKeys: 3,
                availableKeys: 2,
                healthyKeys: 2,
                degradedKeys: 0,
                cooldownKeys: 0,
                exhaustedKeys: 1,
                disabledKeys: 0,
                invalidKeys: 0,
                effectiveAvailableKeys: 2.0,
                availabilityPct: 66.7,
                effectiveAvailabilityPct: 66.7,
                knownQuotaKeysCount: 1,
                estimatedQuotaKeysCount: 1,
                unknownQuotaKeysCount: 0,
                knownRemainingUsd: 25.0,
                estimatedUnknownRemainingUsd: 14.0,
                totalEstimatedRemainingUsd: 39.0,
                knownRunwayDays: 1.3,
                estimatedTotalRunwayDays: 2.0,
                runwayConfidence: "hybrid",
                rateLimitPressurePct: 1.2,
                summaryNote: "Доступно 2 из 3 API/ключей (эффективно 2.0).",
                poolSummary: {
                  free: { pool: "free", label: "Бесплатные модели", total: 1, usable: 1, active: 1, cooldown: 0, trash: 0 },
                  paid: { pool: "paid", label: "Платные модели", total: 2, usable: 1, active: 1, cooldown: 0, trash: 1 },
                  decision: { pool: "decision", label: "Gemini Decision 1", total: 1, usable: 1, active: 1, cooldown: 0, trash: 0 }
                },
                unusedKeysCount: 1,
                unusedKeys: [
                  {
                    id: "vault:kv-dead1",
                    vaultId: "kv-dead1",
                    source: "vault",
                    sourceLabel: "Добавленный ключ",
                    pool: "paid",
                    poolLabel: "Платные модели",
                    label: "OpenAI dead key",
                    keyMasked: "sk-p...dead",
                    provider: "openai",
                    providerLabel: "OpenAI",
                    models: ["gpt-6-astra"],
                    reason: "Баланс/квота исчерпаны (HTTP 402)",
                    requests: 120,
                    successCount: 119,
                    trashedAt: "2026-12-01T10:00:00Z",
                    canRestore: true,
                    canDelete: true
                  }
                ],
                byModel: [
                  { model: "claude-sonnet-5-5", totalKeys: 1, availableKeys: 1, effectiveAvailable: 1.0, unknownQuotaKeys: 0, knownRemainingUsd: 25.0, estimatedRemainingUsd: 0.0, lowStock: false },
                  { model: "gemini-3.6-flash", totalKeys: 2, availableKeys: 1, effectiveAvailable: 1.0, unknownQuotaKeys: 0, knownRemainingUsd: 0.0, estimatedRemainingUsd: 14.0, lowStock: false }
                ],
                slots: [
                  { id: "ch:1", vaultId: null, canManage: false, pool: "paid", poolLabel: "Платные модели", name: "claude-main", source: "new_api", sourceLabel: "New-API", provider: "anthropic", models: ["claude-sonnet-5-5"], state: "healthy", available: true, quotaMode: "exact", knownBalanceUsd: 25.0, usedQuotaUsd: 5.0, healthScore: 100, responseTimeMs: 900, requests: 250, rateLimited: 1, explanation: "Точный остаток $25.00" },
                  { id: "ch:2", vaultId: null, canManage: false, pool: "free", poolLabel: "Бесплатные модели", name: "gem-relay-1", source: "new_api", sourceLabel: "New-API", provider: "gemini", models: ["gemini-3.6-flash"], state: "healthy", available: true, quotaMode: "estimated", knownBalanceUsd: null, estimatedRemainingUsd: 14.0, usedQuotaUsd: 1.0, healthScore: 95, responseTimeMs: 1100, requests: 170, rateLimited: 1, explanation: "Квота скрыта · оценка по 1 исчерп. аналогу: ~$14.00" },
                  { id: "ch:3", vaultId: "kv-act1", canManage: true, pool: "decision", poolLabel: "Gemini Decision 1", keyMasked: "AIza...8899", name: "Decision #1 (AIza...8899)", source: "vault", sourceLabel: "Добавленный ключ", provider: "gemini", providerLabel: "Google Gemini", models: ["gemini-3.1-flash-lite"], state: "healthy", available: true, quotaMode: "unknown", knownBalanceUsd: null, usedQuotaUsd: 0.0, healthScore: 98, responseTimeMs: 420, requests: 80, rateLimited: 0, explanation: "Квота скрыта провайдером · стабилен по 429 и задержке" }
                ]
              },
              gateway: {
                enabled: true,
                newApiOk: true,
                telemetry: { sameModelRetries: 3, streamContinuations: 1, rateLimitedCount: 2, upstreamErrors: 0 }
              },
              availableModels: ["claude-sonnet-5-5", "gemini-3.6-flash"],
              usdRubRate: 83.0426,
              pricingSettings: { discountPct: 0, discountMultiplier: 1, usdRubRate: 83.0426, defaultUsdRubRate: 95, rateMode: "cbr", rateSource: "cbr", cbrUsdRubRate: 83.0426, cbrRateDate: "03.12.2026", isCustom: false },
              planLimits: [
                { planId: "free", name: "Бесплатный", priceRub: 0, priceFormatted: "0 ₽", quotaMultiplier: "1×", has5hLimit: false, weeklyUsagePct: 0, window5hPct: 0, baseWeeklyNormRub: 0, discountedWeeklyNormRub: 0, limit5hRub: 0, limit7dRub: 0, limit5hUsd: 0, limit7dUsd: 0, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 0, limit7dRub: 0 } },
                { planId: "start", name: "Старт", priceRub: 490, priceFormatted: "490 ₽", quotaMultiplier: "1×", has5hLimit: true, weeklyUsagePct: 100, window5hPct: 20, baseWeeklyNormRub: 122.5, discountedWeeklyNormRub: 122.5, limit5hRub: 24.5, limit7dRub: 122.5, limit5hUsd: 0.3, limit7dUsd: 1.48, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 24.5, limit7dRub: 122.5 } },
                { planId: "pro", name: "Про", priceRub: 1990, priceFormatted: "1 990 ₽", quotaMultiplier: "5×", has5hLimit: true, weeklyUsagePct: 100, window5hPct: 20, baseWeeklyNormRub: 497.5, discountedWeeklyNormRub: 497.5, limit5hRub: 99.5, limit7dRub: 497.5, limit5hUsd: 1.2, limit7dUsd: 5.99, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 99.5, limit7dRub: 497.5 } },
                { planId: "ultra", name: "Максимум", priceRub: 9900, priceFormatted: "9 900 ₽", quotaMultiplier: "25×", has5hLimit: false, weeklyUsagePct: 100, window5hPct: 0, baseWeeklyNormRub: 2475, discountedWeeklyNormRub: 2475, limit5hRub: 0, limit7dRub: 2475, limit5hUsd: 0, limit7dUsd: 29.8, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 0, limit7dRub: 2475 } }
              ],
              modelPrices: [
                { modelId: "gigachat3", name: "GigaChat 3", provider: "Сбер", requiredPlan: "free", requiredPlanName: "Бесплатный", priceCurrency: "usd", inputRub: 0, cacheReadRub: 0, outputRub: 0, defaultInputRub: 0, defaultCacheReadRub: 0, defaultOutputRub: 0, inputUsd: 0, cacheReadUsd: 0, outputUsd: 0, defaultInputUsd: 0, defaultCacheReadUsd: 0, defaultOutputUsd: 0, isCustom: false },
                { modelId: "claude-sonnet-5-5", name: "Claude Sonnet 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 166.09, cacheReadRub: 8.3, outputRub: 830.43, defaultInputRub: 166.09, defaultCacheReadRub: 8.3, defaultOutputRub: 830.43, inputUsd: 2, cacheReadUsd: 0.1, outputUsd: 10, defaultInputUsd: 2, defaultCacheReadUsd: 0.1, defaultOutputUsd: 10, isCustom: false },
                { modelId: "claude-opus-5-5", name: "Claude Opus 5.5", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 332.17, cacheReadRub: 16.61, outputRub: 1660.85, defaultInputRub: 332.17, defaultCacheReadRub: 16.61, defaultOutputRub: 1660.85, inputUsd: 4, cacheReadUsd: 0.2, outputUsd: 20, defaultInputUsd: 4, defaultCacheReadUsd: 0.2, defaultOutputUsd: 20, isCustom: false },
                { modelId: "claude-fable-5-2", name: "Claude Fable 5.2", provider: "Anthropic", requiredPlan: "pro", requiredPlanName: "Про", priceCurrency: "usd", inputRub: 664.34, cacheReadRub: 16.61, outputRub: 3321.7, defaultInputRub: 664.34, defaultCacheReadRub: 16.61, defaultOutputRub: 3321.7, inputUsd: 8, cacheReadUsd: 0.2, outputUsd: 40, defaultInputUsd: 8, defaultCacheReadUsd: 0.2, defaultOutputUsd: 40, isCustom: false }
              ]
            })
          };
        }
        if (url === "/api/admin/support/threads?status=all&limit=200") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              threads: [
                {
                  threadId: "support:u:2",
                  code: "SUP-0002",
                  userId: 2,
                  userName: "Анна ИИ",
                  userRole: "ai-user",
                  contact: "+79140002233",
                  status: "open",
                  unreadCount: 1,
                  lastMessage: "Помогите с доступом к ИИ",
                  lastSenderRole: "user",
                  lastMessageAt: "2026-12-01T09:15:00Z",
                  messageCount: 1
                }
              ],
              unreadTotal: 1,
              openCount: 1
            })
          };
        }
        if (url === "/api/admin/support/threads/support%3Au%3A2/messages?limit=200") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              thread: { threadId: "support:u:2", code: "SUP-0002", userId: 2, userName: "Анна ИИ", userRole: "ai-user", contact: "+79140002233", status: "open", unreadCount: 0 },
              messages: [
                { id: "m1", threadId: "support:u:2", senderRole: "user", senderName: "Анна ИИ", body: "Помогите с доступом к ИИ", attachments: [], createdAt: "2026-12-01T09:15:00Z" }
              ]
            })
          };
        }
        if (url === "/api/admin/notifications") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              botConfigured: true,
              botUsername: "vektor_ege_bot",
              adminSelfChatLinked: true,
              siteUrl: "https://vektor-ege.ru",
              summary: {
                totalUsersCount: 12,
                activePaidCount: 4,
                freeUsersCount: 8,
                expiring24hCount: 2,
                expiring72hCount: 5,
                tgTotalBindings: 7,
                tgActiveCount: 6,
                tgMutedCount: 1,
                autoSent7d: 3,
                autoSentTotal: 14,
                campaignsTotal: 1
              },
              rules: [
                {
                  id: "sub_expiry_24h_tg",
                  name: "Оплата подписки · за 1 день (Telegram)",
                  description: "Автоматически за 24 ч.",
                  channel: "telegram",
                  reminderKind: "24h",
                  enabled: true,
                  leadHours: 24,
                  leadEditable: true,
                  titleTemplate: "Осталось меньше суток ({plan})",
                  bodyTemplate: "Продлите до {expiresAt} ({price})",
                  buttonText: "Продлить {plan}",
                  buttonUrl: "{renewUrl}",
                  placeholders: ["{plan}", "{price}", "{expiresAt}", "{renewUrl}"],
                  customized: false
                },
                {
                  id: "sub_expiry_24h_site",
                  name: "Оплата подписки · за 1 день (На сайте)",
                  description: "На сайте за 1 день.",
                  channel: "site",
                  reminderKind: "24h_site",
                  enabled: true,
                  leadHours: 24,
                  leadEditable: true,
                  titleTemplate: "Пора продлить подписку",
                  bodyTemplate: "Тариф «{plan}» действует до {expiresAt}",
                  buttonText: "",
                  buttonUrl: "",
                  placeholders: ["{plan}", "{price}", "{expiresAt}"],
                  customized: false
                },
                {
                  id: "sub_expired_tg",
                  name: "Подписка закончилась (Telegram)",
                  description: "После истечения.",
                  channel: "telegram",
                  reminderKind: "expired",
                  enabled: true,
                  leadHours: 0,
                  leadEditable: false,
                  titleTemplate: "Подписка «{plan}» закончилась",
                  bodyTemplate: "Продлите в 1 клик.",
                  buttonText: "Продлить",
                  buttonUrl: "{renewUrl}",
                  placeholders: ["{plan}", "{price}", "{expiresAt}", "{renewUrl}"],
                  customized: false
                }
              ],
              campaigns: [
                {
                  id: "ntf-camp-1",
                  kind: "manual",
                  channel: "telegram",
                  audience: "expiring_24h",
                  title: "Напоминание о тарифе",
                  body: "Остался 1 день до конца подписки.",
                  recipientsTotal: 2,
                  sentCount: 2,
                  failedCount: 0,
                  createdBy: "+79142764960",
                  createdAt: "2026-12-01T10:00:00Z"
                }
              ],
              recentReminders: [
                {
                  ownerId: "user-2",
                  expiresAt: "2026-12-02T10:00:00Z",
                  kind: "24h",
                  channel: "telegram",
                  chatId: "7002",
                  planId: "pro",
                  sentAt: "2026-12-01T10:05:00Z"
                }
              ]
            })
          };
        }
        if (typeof url === "string" && url.startsWith("/api/admin/notifications/")) {
          const bodyObj = opts && typeof opts.body === "string" ? JSON.parse(opts.body) : {};
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              rules: [],
              sentTelegram: 1,
              failedTelegram: 0,
              skippedTelegram: 0,
              sitePublished: true,
              recipientsTotal: 1,
              result: { subscriptionReminders: [] },
              campaign: {
                id: "ntf-camp-new",
                kind: "manual",
                channel: bodyObj.channel || "telegram",
                audience: bodyObj.audience || "self",
                title: bodyObj.title || "Тест",
                body: bodyObj.body || "Проверка",
                recipientsTotal: 1,
                sentCount: 1,
                failedCount: 0,
                createdBy: "admin",
                createdAt: "2026-12-01T12:00:00Z"
              }
            })
          };
        }
        if (url === "/api/admin/overview") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              ok: true,
              kpi: {
                gmvRub: 184500,
                feeRub: 9225,
                sbpFeeRub: 1845,
                payoutRub: 173430,
                usersCount: 12,
                tutorsCount: 5,
                requestsCount: 8,
                pendingRequestsCount: 2,
                payoutsCount: 3,
                openDisputesCount: 1,
                newTutorApplicationsCount: 2,
                newFeedbackCount: 1,
                pendingRefundsCount: 0,
                outboxPending: 0
              },
              channelShare: [{ channel: "Telegram", count: 3, sharePct: 60 }],
              dailySeries: [],
              storage: { ok: true, mode: "postgres", postgres: "ok", outboxPending: 0 }
            })
          };
        }
        if (url === "/api/me") {
          return {
            ok: true,
            status: 200,
            headers: { get: () => "application/json" },
            json: async () => ({
              user: authed ? { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin", authProvider: "telegram" } : null,
              ai: { enabled: true, provider: "gemini" },
              inviteRequired: false,
              demoMode: true,
              telegramBotUsername: "vektor_ege_bot",
              providers: { local: true, phone: true, telegram: true }
            })
          };
        }
        if (url === "/api/docs") {
          return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ docs: {} }) };
        }
        return { ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => ({ ok: true }) };
      };

      const envAdmGuest = installGlobals({ host: { backend: true, site: "admin" }, fetch: mkAdminFetch(false) });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/views/admin-ai.js"), "frontend/views/admin-ai.js");
      vmRun(readFileText("frontend/views/admin-notifications.js"), "frontend/views/admin-notifications.js");
      vmRun(readFileText("frontend/views/admin.js"), "frontend/views/admin.js");
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      const admGuestHtml = envAdmGuest.elements.get("main").innerHTML;
      assert(
        admGuestHtml.includes("adm-auth-card") &&
        admGuestHtml.includes("Вход в админ-панель") &&
        admGuestHtml.includes("adm-auth-phone") &&
        admGuestHtml.includes("Подтвердить") &&
        admGuestHtml.includes("adm-auth-tg-ico") &&
        admGuestHtml.indexOf("Подтвердить") < admGuestHtml.indexOf("adm-auth-tg-ico") &&
        !admGuestHtml.includes("Отдельная авторизация") &&
        !admGuestHtml.includes("Доступ строго по белому списку") &&
        !admGuestHtml.includes("Если бот уже привязан"),
        "expected minimal /admin auth card with Вход в админ-панель, phone input, and Подтвердить button with Telegram icon on right"
      );

      const envAdmAuthed = installGlobals({ host: { backend: true, site: "admin" }, fetch: mkAdminFetch(true) });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/views/admin-ai.js"), "frontend/views/admin-ai.js");
      vmRun(readFileText("frontend/views/admin-notifications.js"), "frontend/views/admin-notifications.js");
      vmRun(readFileText("frontend/views/admin.js"), "frontend/views/admin.js");
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(14);
      const admSideNavHtml = envAdmAuthed.elements.get("side-nav").innerHTML;
      const admSideTaEl = envAdmAuthed.elements.get("side-ta-slot");
      const admSideTaHtml = admSideTaEl.innerHTML;
      const admSideFootHtml = envAdmAuthed.elements.get("side-foot").innerHTML;
      const admMainHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admSideNavHtml.includes('data-v="tutor-calendar"') &&
        admSideNavHtml.includes('data-v="tutor-comm"') &&
        admSideNavHtml.includes('id="side-nav-more-btn"') &&
        admSideNavHtml.includes('side-nav-more-btn is-active') &&
        admSideNavHtml.includes("Ещё") &&
        !admSideNavHtml.includes('data-v="teacher-agent"') &&
        !admSideNavHtml.includes("Рабочее пространство") &&
        !admSideNavHtml.includes('id="side-nav-more-list"'),
        "expected authenticated /admin collapsed #side-nav to render Календарь, Общение, active Ещё, and omit ИИ / Рабочее пространство"
      );
      assert(
        admSideTaEl.hidden === false &&
        admSideTaHtml.includes('id="ta-new-chat-btn"') &&
        admSideTaHtml.includes("Новый чат") &&
        admSideTaHtml.includes("Чаты") &&
        admSideTaHtml.indexOf('id="ta-new-chat-btn"') < admSideTaHtml.indexOf("Чаты"),
        "expected authenticated /admin #side-ta-slot to be visible and render + Новый чат above Чаты"
      );

      clickAction(envAdmAuthed, { a: "side-nav-more-toggle" });
      await flushMicrotasks(2);
      const admExpandedSideNav = envAdmAuthed.elements.get("side-nav").innerHTML;
      assert(
        admExpandedSideNav.includes('id="side-nav-more-list"') &&
        admExpandedSideNav.includes('data-v="admin-overview"') &&
        admExpandedSideNav.includes('data-v="admin-ai"') &&
        admExpandedSideNav.includes('data-v="admin-disputes"') &&
        admExpandedSideNav.includes('data-v="admin-finance"') &&
        admExpandedSideNav.includes('data-v="admin-users"') &&
        admExpandedSideNav.includes('data-v="admin-notifications"') &&
        admExpandedSideNav.includes('data-v="admin-system"') &&
        !admExpandedSideNav.includes('data-v="admin-tutors"') &&
        !admExpandedSideNav.includes('data-v="admin-feedback"') &&
        admExpandedSideNav.includes("Свернуть"),
        "expected expanding Ещё on /admin #side-nav to show all admin sections (including admin-notifications, without admin-tutors/admin-feedback) and Свернуть"
      );
      clickAction(envAdmAuthed, { a: "side-nav-more-toggle" });
      await flushMicrotasks(2);

      clickAction(envAdmAuthed, { a: "mob-drawer-toggle" });
      await flushMicrotasks(2);
      const admMobDrawerHtml = envAdmAuthed.elements.get("mobile-drawer").innerHTML;
      assert(
        admMobDrawerHtml.includes('data-v="tutor-calendar"') &&
        admMobDrawerHtml.includes('data-v="tutor-comm"') &&
        admMobDrawerHtml.includes('data-a="mob-drawer-more-toggle"') &&
        admMobDrawerHtml.includes('id="mob-drawer-chats"') &&
        admMobDrawerHtml.includes('id="mob-drawer-new-chat"') &&
        admMobDrawerHtml.includes('data-a="admin-auth-logout"') &&
        !admMobDrawerHtml.includes('data-v="tutor-profile"'),
        "expected /admin mobile drawer to use unified Календарь/Общение/Ещё + chats + Новый чат + admin logout"
      );
      clickAction(envAdmAuthed, { a: "mob-drawer-more-toggle" });
      await flushMicrotasks(2);
      assert(
        envAdmAuthed.elements.get("mobile-drawer").innerHTML.includes('id="mob-drawer-more-list"') &&
        envAdmAuthed.elements.get("mobile-drawer").innerHTML.includes('data-v="admin-overview"') &&
        envAdmAuthed.elements.get("mobile-drawer").innerHTML.includes('data-v="admin-notifications"') &&
        envAdmAuthed.elements.get("mobile-drawer").innerHTML.includes('data-v="admin-system"'),
        "expected /admin mobile drawer Ещё toggle to expand admin sections including admin-notifications"
      );
      clickAction(envAdmAuthed, { a: "mob-drawer-close" });
      await flushMicrotasks(2);

      clickAction(envAdmAuthed, { a: "ta-new-session" });
      await flushMicrotasks(6);
      const admTaMainHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admTaMainHtml.includes("ta-workspace-body is-unified-side") &&
        admTaMainHtml.includes('id="ta-mode-seg"') &&
        !admTaMainHtml.includes('id="ta-res-toggle"') &&
        !admTaMainHtml.includes('id="ta-auto-toggle"') &&
        !admTaMainHtml.includes('id="ta-entity-rail"') &&
        !admTaMainHtml.includes('id="ta-rail-toggle"') &&
        !envAdmAuthed.elements.get("top-ta-mode").hidden &&
        envAdmAuthed.elements.get("top-ta-mode").innerHTML.includes("Чаты"),
        "expected /admin + Новый чат in Чат mode to hide Ресурсы and Автоматизация buttons and enable #top-ta-mode"
      );
      clickAction(envAdmAuthed, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(4);
      const admTaWorkHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admTaWorkHtml.includes('id="ta-res-toggle"') &&
        admTaWorkHtml.includes('id="ta-auto-toggle"') &&
        admTaWorkHtml.indexOf('class="ta-session-bar-right"') < admTaWorkHtml.indexOf('id="ta-res-toggle"'),
        "expected /admin Работа mode to show Ресурсы and Автоматизация buttons in .ta-session-bar-right"
      );
      clickAction(envAdmAuthed, { a: "ta-main-mode", mode: "chat" });
      await flushMicrotasks(4);
      const admTaBackChatHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        !admTaBackChatHtml.includes('id="ta-res-toggle"') &&
        !admTaBackChatHtml.includes('id="ta-auto-toggle"'),
        "expected /admin switching back to Чат mode to hide Ресурсы and Автоматизация again"
      );
      clickAction(envAdmAuthed, { a: "go", v: "admin-overview" });
      await flushMicrotasks(6);
      assert(
        admSideFootHtml.includes("side-tutor-bal") &&
        admSideFootHtml.includes("Внести") &&
        admSideFootHtml.includes("Вывести") &&
        admSideFootHtml.includes('class="me side-profile-btn is-static"') &&
        !admSideFootHtml.includes('data-v="tutor-profile"') &&
        !admSideFootHtml.includes('data-v="profile"') &&
        admSideFootHtml.includes('data-a="admin-auth-logout"'),
        "expected authenticated /admin side-foot to include static user badge (no profile link), balance widget, and admin logout"
      );
      assert(
        envAdmAuthed.elements.get("top-profile").hidden === true &&
        envAdmAuthed.elements.get("top-balance-slot").hidden === true &&
        envAdmAuthed.elements.get("top-balance-slot").innerHTML === "",
        "expected /admin mobile #top-profile and #top-balance-slot to be hidden (clean admin topbar)"
      );
      assert(
        admMainHtml.includes("Сводка платформы") && admMainHtml.includes("184") && admMainHtml.includes("adm-kpi-card"),
        "expected authenticated /admin main view to render admin overview KPIs"
      );

      clickAction(envAdmAuthed, { a: "go", v: "tutor-profile" });
      await flushMicrotasks(4);
      clickAction(envAdmAuthed, { a: "go", v: "profile" });
      await flushMicrotasks(4);
      assert(
        envAdmAuthed.elements.get("main").innerHTML.includes("Сводка платформы") &&
        !envAdmAuthed.elements.get("main").innerHTML.includes("Рабочий режим") &&
        !envAdmAuthed.elements.get("main").innerHTML.includes("Профили для поиска"),
        "expected /admin go('tutor-profile') and go('profile') to stay blocked and not open tutor/student profile view"
      );

      clickAction(envAdmAuthed, { a: "go", v: "admin-users" });
      await flushMicrotasks(10);
      const admUsersTabbarHtml = envAdmAuthed.elements.get("tabbar").innerHTML;
      assert(
        admUsersTabbarHtml.includes('data-v="admin-users" aria-current="page"') &&
        !admUsersTabbarHtml.includes('data-a="mobile-more-toggle" aria-current="page"'),
        "expected /admin mobile tabbar to highlight Люди without false-highlighting Ещё on admin-users"
      );
      let admUsersHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admUsersHtml.includes("adm-users-table") &&
        admUsersHtml.includes('data-label="Пользователь"') &&
        admUsersHtml.includes('data-label="Подписка ИИ"') &&
        admUsersHtml.includes('data-label="Лимиты ИИ (5ч / 7д)"') &&
        admUsersHtml.includes('data-a="adm-user-quota-open"') &&
        admUsersHtml.includes('data-a="adm-user-quota-reset-quick"') &&
        admUsersHtml.includes("↻ Сброс") &&
        admUsersHtml.includes("48") &&
        admUsersHtml.includes("/ 80 ₽") &&
        admUsersHtml.includes("60%") &&
        admUsersHtml.includes("Свой лимит") &&
        admUsersHtml.includes("5ч: без лимита") &&
        admUsersHtml.includes('data-label="Баланс и статус"') &&
        admUsersHtml.includes('data-a="adm-phone-sub-toggle"') &&
        admUsersHtml.includes("Фильтры") &&
        admUsersHtml.includes("Анна ИИ") &&
        admUsersHtml.includes("+7 (914) 000-22-33") &&
        admUsersHtml.includes("Почта не указана") &&
        admUsersHtml.includes("Google ✓") &&
        admUsersHtml.includes("GitHub ✓") &&
        admUsersHtml.includes("Telegram @alex_adm") &&
        admUsersHtml.includes('data-a="adm-user-delete-open"') &&
        admUsersHtml.includes("Чёрный список") &&
        admUsersHtml.includes('data-a="adm-user-role-toggle"') &&
        admUsersHtml.includes('data-role="student"') &&
        admUsersHtml.includes('data-role="tutor"') &&
        admUsersHtml.includes('data-role="ai-user"') &&
        admUsersHtml.includes('data-role="admin"') &&
        admUsersHtml.includes('data-adm-change="user-plan"') &&
        admUsersHtml.includes("Старт") &&
        admUsersHtml.includes("Про") &&
        admUsersHtml.includes("Максимум") &&
        admUsersHtml.includes('data-a="adm-user-balance-open"') &&
        admUsersHtml.includes('data-a="adm-user-verify-toggle"') &&
        admUsersHtml.includes("Снять галочку") &&
        admUsersHtml.includes("Выдать галочку ✓") &&
        admUsersHtml.includes('data-a="adm-user-top-open"') &&
        admUsersHtml.includes("Поднять в топ") &&
        admUsersHtml.includes("Убрать из топа") &&
        admUsersHtml.includes("В топе до 10.12.2026") &&
        admUsersHtml.includes("2") &&
        admUsersHtml.includes("500"),
        "expected /admin Пользователи tab to render multi-role toggles, verification & timed top controls, AI subscription selector, real wallet balance, mobile card data-labels, and actions"
      );

      clickAction(envAdmAuthed, { a: "adm-user-quota-reset-quick", id: "2", name: "Анна ИИ", fromTab: "admin-users" });
      await flushMicrotasks(6);
      assert(
        adminQuotaPosts.length >= 1 &&
        adminQuotaPosts[adminQuotaPosts.length - 1].url === "/api/admin/users/2/ai-quota" &&
        adminQuotaPosts[adminQuotaPosts.length - 1].body.resetUsageNow === true,
        "expected quick ↻ Сброс button in Users table to post { resetUsageNow: true }"
      );

      clickAction(envAdmAuthed, { a: "adm-user-quota-open", id: "2", name: "Анна ИИ", fromTab: "admin-users" });
      await flushMicrotasks(2);
      const admQuotaModalHtml = envAdmAuthed.elements.get("modal-root").innerHTML;
      assert(
        admQuotaModalHtml.includes("Лимиты ИИ: Анна ИИ") &&
        admQuotaModalHtml.includes("adm-user-ai-quota-submit") &&
        admQuotaModalHtml.includes("adm-user-quota-reset-usage") &&
        admQuotaModalHtml.includes("adm-user-quota-clear") &&
        admQuotaModalHtml.includes("adm-user-quota-grant-preset") &&
        admQuotaModalHtml.includes('id="adm-uq-grant"') &&
        admQuotaModalHtml.includes("adm-user-quota-grant-apply") &&
        admQuotaModalHtml.includes('id="adm-uq-grant-preview"') &&
        admQuotaModalHtml.includes("user-quota-sync") &&
        !admQuotaModalHtml.includes("adm-quota-free-warn"),
        "expected adm-user-quota-open to render user-ai-quota sheet modal with proportional grant presets, preview, reset, revert actions, and no free-plan warning on paid tier"
      );
      clickAction(envAdmAuthed, { a: "adm-user-quota-grant-preset", win: "7d", amt: "500" });
      await flushMicrotasks(2);
      assert(
        envAdmAuthed.elements.get("modal-root").innerHTML.includes("+500"),
        "expected +500 ₽ grant preset click to update proportional grant preview"
      );
      clickAction(envAdmAuthed, { a: "adm-user-quota-grant-apply", id: "2" });
      await flushMicrotasks(6);
      const lastGrantPost = adminQuotaPosts[adminQuotaPosts.length - 1];
      assert(
        lastGrantPost &&
        lastGrantPost.url === "/api/admin/users/2/ai-quota" &&
        lastGrantPost.body.addBudgetRub === 500 &&
        lastGrantPost.body.addBudgetWindow === "7d" &&
        lastGrantPost.body.resetUsageNow === true,
        "expected adm-user-quota-grant-apply to submit { addBudgetRub: 500, addBudgetWindow: '7d', resetUsageNow: true }"
      );

      clickAction(envAdmAuthed, { a: "adm-user-quota-open", id: "3", name: "Free Тест", fromTab: "admin-users" });
      await flushMicrotasks(2);
      const admFreeQuotaModalHtml = envAdmAuthed.elements.get("modal-root").innerHTML;
      assert(
        admFreeQuotaModalHtml.includes("Лимиты ИИ: Free Тест") &&
        admFreeQuotaModalHtml.includes("adm-quota-free-warn") &&
        admFreeQuotaModalHtml.includes("Бесплатный"),
        "expected adm-user-quota-open on Free plan user to display .adm-quota-free-warn warning"
      );
      clickAction(envAdmAuthed, { a: "adm-modal-close" });
      await flushMicrotasks(2);

      clickAction(envAdmAuthed, { a: "adm-phone-sub-toggle" });
      await flushMicrotasks(2);
      assert(
        envAdmAuthed.elements.get("main").innerHTML.includes("adm-phone-sub-card is-collapsed"),
        "expected adm-phone-sub-toggle to collapse pre-grant form card"
      );
      clickAction(envAdmAuthed, { a: "adm-phone-sub-toggle" });
      await flushMicrotasks(2);
      assert(
        !envAdmAuthed.elements.get("main").innerHTML.includes("adm-phone-sub-card is-collapsed"),
        "expected second adm-phone-sub-toggle click to expand pre-grant form card"
      );

      clickAction(envAdmAuthed, { a: "adm-users-filters-toggle" });
      await flushMicrotasks(4);
      admUsersHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admUsersHtml.includes("Все пользователи") &&
        admUsersHtml.includes("Админы") &&
        admUsersHtml.includes("Преподаватели") &&
        admUsersHtml.includes("Студенты") &&
        admUsersHtml.includes("Тариф ИИ:") &&
        admUsersHtml.includes("Бесплатный"),
        "expected clicking Фильтры to reveal role and AI plan filter buttons"
      );

      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-users", v: "whitelist" });
      await flushMicrotasks(8);
      assert(
        envAdmAuthed.elements.get("main").innerHTML.includes("adm-users-table") &&
        envAdmAuthed.elements.get("main").innerHTML.includes('data-label="Номер телефона"') &&
        envAdmAuthed.elements.get("main").innerHTML.includes("Владелец"),
        "expected Белый список tab to render as a table with mobile card labels"
      );

      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-users", v: "blacklist" });
      await flushMicrotasks(8);
      assert(
        envAdmAuthed.elements.get("main").innerHTML.includes("adm-users-table") &&
        envAdmAuthed.elements.get("main").innerHTML.includes('data-label="Телефон / Пользователь"') &&
        envAdmAuthed.elements.get("main").innerHTML.includes("Спамер"),
        "expected Чёрный список tab to render as a table with mobile card labels"
      );

      clickAction(envAdmAuthed, { a: "go", v: "admin-system" });
      await flushMicrotasks(8);
      const admSysHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admSysHtml.includes("Инфраструктура и Ops") &&
        admSysHtml.includes("Планировщик и бэкапы") &&
        admSysHtml.includes("Outbox") &&
        !admSysHtml.includes('data-v="users"') &&
        !admSysHtml.includes('data-v="whitelist"'),
        "expected /admin Система tab to contain only ops, scheduler, and outbox"
      );

      clickAction(envAdmAuthed, { a: "go", v: "admin-support" });
      await flushMicrotasks(10);
      const admSupportCommHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admSupportCommHtml.includes("SUP-0002") &&
        admSupportCommHtml.includes("Анна ИИ") &&
        admSupportCommHtml.includes("Поддержка") &&
        admSupportCommHtml.includes("Ответить SUP-0002 (Анна ИИ)"),
        "expected /admin Общение Поддержка tab to render support chat with code, username, and targeted reply placeholder"
      );

      clickAction(envAdmAuthed, { a: "go", v: "teacher-agent" });
      await flushMicrotasks(6);
      assert(
        envAdmAuthed.elements.get("main").innerHTML.includes("ta-workspace") || envAdmAuthed.elements.get("main").innerHTML.includes("ta-"),
        "expected clicking ИИ inside /admin to render teacher-agent view"
      );

      // Переключатель мульти-ролей в /admin -> Пользователи
      clickAction(envAdmAuthed, { a: "go", v: "admin-users" });
      await flushMicrotasks(8);
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-users", v: "users" });
      await flushMicrotasks(8);
      clickAction(envAdmAuthed, { a: "adm-user-role-toggle", id: "2", role: "tutor" });
      await flushMicrotasks(4);
      const admAfterToggle = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admAfterToggle.includes('data-a="adm-user-role-toggle" data-id="2" data-role="tutor" aria-pressed="true"') &&
        admAfterToggle.includes('data-a="adm-user-role-toggle" data-id="2" data-role="ai-user" aria-pressed="true"'),
        "expected toggling tutor role on user #2 in /admin to keep existing ai-user role and mark both aria-pressed=true"
      );

      // Дашборд ИИ-аналитики, дневного расхода и умного пула ключей (/admin -> admin-ai)
      clickAction(envAdmAuthed, { a: "go", v: "admin-ai" });
      await flushMicrotasks(10);
      let admAiHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admAiHtml.includes("Аналитика ИИ и API-ключи") &&
        admAiHtml.includes("Всего вызовов") &&
        admAiHtml.includes("420") &&
        admAiHtml.includes("Средний расход в день") &&
        admAiHtml.includes("2 / 3") &&
        admAiHtml.includes("claude-sonnet-5-5") &&
        admAiHtml.includes("gemini-3.6-flash") &&
        admAiHtml.includes("Распределение расхода и квот"),
        "expected /admin admin-ai dashboard to render KPI cards, daily burn, smart 2/3 keys capacity, and stacked chart"
      );
      clickAction(envAdmAuthed, { a: "adm-ai-pick-model", model: "claude-sonnet-5-5" });
      await flushMicrotasks(1);
      const admAiPickingHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        !admAiPickingHtml.includes("Загружаем данные") &&
        admAiPickingHtml.includes("Распределение расхода и квот") &&
        admAiPickingHtml.includes("adm-ai-model-pill is-reset") &&
        admAiPickingHtml.includes("× Все модели") &&
        admAiPickingHtml.includes('adm-ai-legend-item is-picked" data-a="adm-ai-pick-model" data-model="claude-sonnet-5-5" aria-pressed="true"'),
        "expected clicking chart legend model to keep dashboard mounted (no height collapse / scroll reset), show one-click reset pill, and highlight picked legend item"
      );
      await flushMicrotasks(8);
      clickAction(envAdmAuthed, { a: "adm-ai-window", v: "7d" });
      await flushMicrotasks(1);
      assert(
        !envAdmAuthed.elements.get("main").innerHTML.includes("Загружаем данные") &&
        envAdmAuthed.elements.get("main").innerHTML.includes("Распределение расхода и квот"),
        "expected switching aiWindow to keep dashboard mounted while reloading"
      );
      await flushMicrotasks(8);
      clickAction(envAdmAuthed, { a: "adm-ai-pick-model", model: "claude-sonnet-5-5" });
      await flushMicrotasks(8);
      assert(
        !envAdmAuthed.elements.get("main").innerHTML.includes("adm-ai-legend-item is-picked"),
        "expected second click on picked legend model to reset model filter back to all"
      );
      clickAction(envAdmAuthed, { a: "adm-ai-dist-chart", v: "area" });
      clickAction(envAdmAuthed, { a: "adm-ai-bottom-tab", v: "rank" });
      await flushMicrotasks(4);
      admAiHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        (admAiHtml.includes("64.2") || admAiHtml.includes("58.0 t/s")) &&
        admAiHtml.includes('data-label="Модель"'),
        "expected admin-ai bottom ranking tab and area chart toggle to render model throughput metrics with mobile card labels"
      );
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-ai", v: "keys" });
      await flushMicrotasks(4);
      const admAiKeysHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admAiKeysHtml.includes("Бесплатные модели") &&
        admAiKeysHtml.includes("Платные модели") &&
        admAiKeysHtml.includes("Gemini Decision 1") &&
        admAiKeysHtml.includes("Умное добавление API-ключей") &&
        admAiKeysHtml.includes("adm-ai-keys-add") &&
        admAiKeysHtml.includes("Реестр ключей и каналов оркестратора") &&
        admAiKeysHtml.includes('data-label="Канал / Ключ"') &&
        admAiKeysHtml.includes("claude-main") &&
        admAiKeysHtml.includes("gem-relay-1") &&
        admAiKeysHtml.includes("Оценка по аналогам") &&
        admAiKeysHtml.includes("Неиспользуемые ключи (Свалка)") &&
        admAiKeysHtml.includes("sk-p...dead"),
        "expected admin-ai Keys subtab to show 3-pool selector, smart key input form, active registry, and unused keys graveyard"
      );
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-ai", v: "users" });
      await flushMicrotasks(4);
      const admAiUsersHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admAiUsersHtml.includes("ЦБ РФ: 83.0426 ₽/$ · 03.12.2026") &&
        admAiUsersHtml.includes("Анна ИИ") &&
        admAiUsersHtml.includes('data-label="Пользователь"') &&
        admAiUsersHtml.includes("Доступно (5ч / 7д)") &&
        admAiUsersHtml.includes("210") &&
        admAiUsersHtml.includes("/ 400 ₽ (52%)") &&
        admAiUsersHtml.includes('data-a="adm-user-quota-reset-quick"') &&
        admAiUsersHtml.includes('data-a="adm-user-quota-open"') &&
        admAiUsersHtml.includes("Маржа (тариф − ИИ)"),
        "expected admin-ai Users subtab to show official CBR rate chip plus per-user live limits and subscription margin"
      );
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-ai", v: "limits" });
      await flushMicrotasks(4);
      const admAiLimitsHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admAiLimitsHtml.includes("Лимиты тарифов по реальным ценам API") &&
        admAiLimitsHtml.includes("Уровень скидки подписки и курс ЦБ РФ") &&
        admAiLimitsHtml.includes('<span class="adm-lim-cbr-text num" id="adm-lim-cbr-inline">') &&
        admAiLimitsHtml.includes('type="text" inputmode="decimal"') &&
        admAiLimitsHtml.includes("ЦБ РФ: 83.0426 ₽/$ (03.12.2026)") &&
        admAiLimitsHtml.includes("Множитель API: ×1") &&
        admAiLimitsHtml.includes("100% база (₽/нед)") &&
        admAiLimitsHtml.includes('data-adm-input="ai-plan-limit-base"') &&
        admAiLimitsHtml.includes("умолч. база: 122.5 ₽/нед") &&
        admAiLimitsHtml.includes("Реальный прайс API по моделям ($ за 1M токенов)") &&
        admAiLimitsHtml.includes("Вход ($/1M)") &&
        admAiLimitsHtml.includes("Кэш ($/1M)") &&
        admAiLimitsHtml.includes("Выход ($/1M)") &&
        admAiLimitsHtml.includes("→ 332.17 ₽ · умолч. $4") &&
        admAiLimitsHtml.includes('data-label="Тариф"') &&
        admAiLimitsHtml.includes("Claude Opus 5.5") &&
        admAiLimitsHtml.includes("Claude Fable 5.2") &&
        admAiLimitsHtml.includes("832.1K / 7д") &&
        admAiLimitsHtml.includes("1.66M / 7д") &&
        admAiLimitsHtml.includes("416K / 7д") &&
        !admAiLimitsHtml.includes('data-a="adm-ai-pricing-use-cbr"') &&
        !admAiLimitsHtml.includes("Подставить официальный курс ЦБ РФ") &&
        !admAiLimitsHtml.includes("Авто (ЦБ РФ)") &&
        !admAiLimitsHtml.includes("Свой курс") &&
        !admAiLimitsHtml.includes("20% · 1.25×") &&
        !admAiLimitsHtml.includes('data-a="adm-ai-pricing-preset"') &&
        !admAiLimitsHtml.includes("Вес моделей"),
        "expected admin-ai Limits subtab to render read-only inline CBR text, decimal text inputs, custom base norm column without preset/fill-CBR buttons, USD-first model prices, and Pro capacities"
      );

      const mockDiscInp = { value: "0" };
      const mockRateInp = { value: "83.0426" };
      const mockMultEl = { textContent: "" };
      const mockRateHintEl = { textContent: "" };
      const mockBaseHintProEl = { textContent: "" };
      const mockBudProEl = { innerHTML: "" };
      const mockPrevEl = { innerHTML: "" };
      const mockSubOpusIn = { textContent: "" };
      envAdmAuthed.elements.set("adm-lim-discount-inp", mockDiscInp);
      envAdmAuthed.elements.set("adm-lim-rate-inp", mockRateInp);
      envAdmAuthed.elements.set("adm-lim-discount-mult", mockMultEl);
      envAdmAuthed.elements.set("adm-lim-rate-hint", mockRateHintEl);
      envAdmAuthed.elements.set("adm-lim-base-hint-pro", mockBaseHintProEl);
      envAdmAuthed.elements.set("adm-lim-budget-pro", mockBudProEl);
      envAdmAuthed.elements.set("adm-lim-discount-preview", mockPrevEl);
      envAdmAuthed.elements.set("adm-mp-sub-in-claude-opus-5-5", mockSubOpusIn);

      mockRateInp.value = "90";
      globalThis.EGE.views.admin.handleInput({ value: "90", dataset: { admInput: "ai-pricing-rate" } });
      assert(
        mockSubOpusIn.textContent.includes("→ 360 ₽"),
        "expected typing manual rate 90 to update USD->RUB converter hint live: got " + mockSubOpusIn.textContent
      );
      mockRateInp.value = "83.0426";
      globalThis.EGE.views.admin.handleInput({ value: "83.0426", dataset: { admInput: "ai-pricing-rate" } });
      assert(
        mockSubOpusIn.textContent.includes("→ 332.17 ₽") &&
        mockRateHintEl.textContent === "Курс конвертации цен API из $ в ₽",
        "expected typing CBR rate 83.0426 back to update converter hint cleanly: got " + mockSubOpusIn.textContent + ", hint=" + mockRateHintEl.textContent
      );

      mockDiscInp.value = "78,231";
      globalThis.EGE.views.admin.handleInput({ value: "78,231", dataset: { admInput: "ai-pricing-discount" } });
      assert(
        mockMultEl.textContent.includes("×4.5937"),
        "expected typing fractional discount 78,231 to compute 4-decimal multiplier ×4.5937: got " + mockMultEl.textContent
      );
      clickAction(envAdmAuthed, { a: "adm-ai-pricing-save" });
      await flushMicrotasks(4);

      mockDiscInp.value = "50";
      globalThis.EGE.views.admin.handleInput({ value: "50", dataset: { admInput: "ai-pricing-discount" } });
      globalThis.EGE.views.admin.handleInput({ value: "600", dataset: { admInput: "ai-plan-limit-base", id: "pro" } });
      globalThis.EGE.views.admin.handleInput({ value: "80", dataset: { admInput: "ai-plan-limit-pct7", id: "pro" } });
      globalThis.EGE.views.admin.handleInput({ value: "5", dataset: { admInput: "ai-model-price-in", id: "claude-opus-5-5" } });
      assert(
        mockRateInp.value === "83.0426" &&
        mockDiscInp.value === "50" &&
        mockMultEl.textContent.includes("×2") &&
        mockBaseHintProEl.textContent.includes("со скидкой 1 200 ₽") &&
        mockBudProEl.innerHTML.includes("960 ₽") &&
        mockBudProEl.innerHTML.includes("192 ₽") &&
        mockPrevEl.innerHTML.includes("1 200") &&
        mockSubOpusIn.textContent.includes("→ 415.21 ₽"),
        "expected typed 50% discount (×2), custom base 600 RUB, 80% weekly norm, and $5 input to recalculate Pro budget and USD->RUB converter hint live: got mult=" + mockMultEl.textContent + ", base=" + mockBaseHintProEl.textContent + ", bud=" + mockBudProEl.innerHTML + ", opus=" + mockSubOpusIn.textContent
      );

      clickAction(envAdmAuthed, { a: "adm-ai-pricing-save" });
      await flushMicrotasks(4);
      clickAction(envAdmAuthed, { a: "adm-ai-plan-limit-save", id: "pro" });
      await flushMicrotasks(4);
      clickAction(envAdmAuthed, { a: "adm-ai-model-price-save", id: "claude-opus-5-5" });
      await flushMicrotasks(4);
      clickAction(envAdmAuthed, { a: "adm-ai-pricing-refresh-cbr" });
      await flushMicrotasks(4);
      assert(
        adminPricingPosts.length === 2 &&
        adminPricingPosts[0].discountPct === 78.231 &&
        adminPricingPosts[0].rateMode === "cbr" &&
        adminPricingPosts[0].usdRubRate === undefined &&
        adminPricingPosts[1].discountPct === 50 &&
        adminPricingPosts[1].rateMode === "cbr" &&
        adminPlanLimitPosts.length === 1 &&
        adminPlanLimitPosts[0].planId === "pro" &&
        adminPlanLimitPosts[0].body.has5hLimit === true &&
        adminPlanLimitPosts[0].body.baseWeeklyNormRub === 600 &&
        adminPlanLimitPosts[0].body.weeklyUsagePct === 80 &&
        adminPlanLimitPosts[0].body.window5hPct === 20 &&
        adminModelPricePosts.length === 1 &&
        adminModelPricePosts[0].body.inputUsd === 5 &&
        adminModelPricePosts[0].body.cacheReadUsd === 0.2 &&
        adminModelPricePosts[0].body.outputUsd === 20 &&
        adminCbrRefreshes.length === 1 &&
        envAdmAuthed.elements.get("main").innerHTML.includes("84.5 ₽/$ (04.12.2026)"),
        "expected saving fractional 78.231% & 50% CBR discounts, custom baseWeeklyNormRub, percent plan limit, USD model price, and refreshing CBR rate to send exact payloads and update UI"
      );

      // Изменение скидки без отдельного нажатия «Применить» авто-сохраняется при нажатии «Сохранить» на строке тарифа
      globalThis.EGE.views.admin.handleInput({ value: "25", dataset: { admInput: "ai-pricing-discount" } });
      globalThis.EGE.views.admin.handleInput({ value: "150", dataset: { admInput: "ai-plan-limit-base", id: "start" } });
      clickAction(envAdmAuthed, { a: "adm-ai-plan-limit-save", id: "start" });
      await flushMicrotasks(6);
      assert(
        adminPricingPosts.length === 3 &&
        adminPricingPosts[2].discountPct === 25 &&
        adminPlanLimitPosts.length === 2 &&
        adminPlanLimitPosts[1].planId === "start" &&
        adminPlanLimitPosts[1].body.baseWeeklyNormRub === 150,
        "expected saving a plan limit row with unsaved pricing draft to auto-apply pricingSettings before setPlanLimit"
      );

      // Раздел «Уведомления» (/admin -> admin-notifications): правила, рассылка и история
      clickAction(envAdmAuthed, { a: "go", v: "admin-notifications" });
      await flushMicrotasks(10);
      const admNtfRulesHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admNtfRulesHtml.includes("Уведомления и напоминания") &&
        admNtfRulesHtml.includes("Истекают ≤ 24 ч") &&
        admNtfRulesHtml.includes("@vektor_ege_bot подключён") &&
        admNtfRulesHtml.includes("Оплата подписки · за 1 день (Telegram)") &&
        admNtfRulesHtml.includes("Оплата подписки · за 1 день (На сайте)") &&
        admNtfRulesHtml.includes('data-a="adm-ntf-rule-save"') &&
        admNtfRulesHtml.includes('data-a="adm-ntf-rule-test"'),
        "expected admin-notifications rules subtab to render KPIs, bot status, and 1-day Telegram/Site rules"
      );
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-notifications", v: "broadcast" });
      await flushMicrotasks(4);
      const admNtfBcHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admNtfBcHtml.includes("Новая рассылка") &&
        admNtfBcHtml.includes("Как увидит пользователь") &&
        admNtfBcHtml.includes('data-a="adm-ntf-bc-channel"') &&
        admNtfBcHtml.includes('data-a="adm-ntf-bc-send"'),
        "expected admin-notifications broadcast subtab to render composer, channel selector, and live preview"
      );
      clickAction(envAdmAuthed, { a: "adm-subtab", tab: "admin-notifications", v: "history" });
      await flushMicrotasks(4);
      const admNtfHistHtml = envAdmAuthed.elements.get("main").innerHTML;
      assert(
        admNtfHistHtml.includes("История ручных рассылок") &&
        admNtfHistHtml.includes("Напоминание о тарифе") &&
        admNtfHistHtml.includes("Отправленные авто-напоминания") &&
        admNtfHistHtml.includes("user-2"),
        "expected admin-notifications history subtab to render campaigns and automated reminders"
      );

      const admCssText = readFileText("frontend/styles/admin.css");
      const baseCssText = readFileText("ux-ui/styles/base.css");
      assert(
        admCssText.includes("body[data-admin=\"1\"] .topbar") &&
        admCssText.includes("body[data-admin=\"1\"][data-auth=\"1\"] .main") &&
        admCssText.includes(":root[data-theme=\"dark\"] .adm-auth-shell") &&
        admCssText.includes(".adm-inline-select") &&
        admCssText.includes(".adm-users-table td select.adm-tbl-select") &&
        admCssText.includes(".adm-users-table td[colspan]:last-child") &&
        admCssText.includes("background-image: url(\"data:image/svg+xml") &&
        admCssText.includes(".adm-subtabs") &&
        admCssText.includes("flex-wrap: nowrap") &&
        admCssText.includes(".adm-users-table td::before") &&
        admCssText.includes(".adm-ai-legend-item.is-picked") &&
        admCssText.includes(".adm-wrap.is-refreshing") &&
        admCssText.includes("--surface-aura") &&
        admCssText.includes(".adm-ai-kpi-tag.is-warn") &&
        admCssText.includes(".adm-ai-kpi-tag.is-bad") &&
        baseCssText.includes("--surface-aura") &&
        baseCssText.includes("--surface-aura-soft"),
        "expected admin.css and ux-ui base.css to define --surface-aura gradient tokens, warn/bad tags, mobile topbar cleanup, custom select chevron, single-row subtabs, mobile tables, and chart legend/refresh states"
      );
    }

    // БЛОК 42: Строгий эквайринг (без ключей и ALLOW_DEMO_PAYMENTS=0 — нет фейкового баланса и бесплатной покупки тарифа)
    {
      let checkoutAttempts = 0;
      const strictUser = {
        id: 808,
        username: "strict_u",
        displayName: "Строгий Тест",
        role: "student",
        roles: ["student", "ai-user"],
        isAdmin: false
      };
      const envStrict = installGlobals({
        host: { backend: true },
        fetch: async (url, init) => {
          const j = (status, obj) => ({ ok: status >= 200 && status < 300, status, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j(200, {
              user: strictUser,
              ai: { enabled: true, provider: "mock" },
              demoMode: true,
              payments: { provider: "none", enabled: false, demoPaymentsAllowed: false },
              providers: { local: true, phone: true }
            });
          }
          if (url === "/api/docs") return j(200, { ok: true, docs: {} });
          if (url === "/api/wallet") return j(200, { ok: true, wallet: { balanceRub: 0, frozenRub: 0, ledger: [] } });
          if (url.startsWith("/api/market/state")) {
            return j(200, {
              ok: true,
              authenticated: true,
              wallet: { balanceRub: 0, frozenRub: 0, savedCards: [], ledger: [] },
              bookings: [],
              contacts: {},
              disputes: [],
              tutors: [],
              leads: [],
              directions: [],
              reviewsSummary: {}
            });
          }
          if (url === "/api/teacher-agent/state") {
            return j(200, {
              ok: true,
              plan: { id: "free", name: "Бесплатный" },
              subscription: { planId: "free", planName: "Бесплатный", status: "free", priceRub: 0 },
              plans: [
                { id: "free", name: "Бесплатный", priceRub: 0, priceFormatted: "0 ₽" },
                { id: "start", name: "Старт", priceRub: 490, priceFormatted: "490 ₽" },
                { id: "pro", name: "Про", priceRub: 1990, priceFormatted: "1 990 ₽" },
                { id: "ultra", name: "Максимум", priceRub: 9900, priceFormatted: "9 900 ₽" }
              ],
              paymentsConfigured: false,
              paymentProvider: "none",
              subscriptionDemoAllowed: false,
              threads: []
            });
          }
          if (url === "/api/teacher-agent/subscription/checkout" && init && init.method === "POST") {
            checkoutAttempts += 1;
            return j(503, { detail: { code: "payments_not_configured", message: "Онлайн-оплата временно недоступна" } });
          }
          return j(200, { ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);

      assert(
        globalThis.EGE.views.tutorCabinet.getWalletSummary().availableRub === 0,
        "expected tutorCabinet.getWalletSummary().availableRub === 0 when demoPaymentsAllowed === false"
      );

      clickAction(envStrict, { a: "bal-open" });
      await flushMicrotasks(4);
      const strictBalModal = envStrict.elements.get("modal-root").innerHTML;
      assert(
        strictBalModal.includes("Онлайн-эквайринг (СБП / карта РФ) ещё не подключён") &&
        strictBalModal.includes("Платёжный шлюз не подключён") &&
        strictBalModal.includes('id="bal-submit-btn" disabled'),
        "expected bal-open with demoPaymentsAllowed=false & enabled=false to show notice and disable submit button"
      );
      envStrict.emitDoc("submit", {
        target: {
          closest: (sel) => (sel && sel.includes("form") ? {
            dataset: { f: "bal-custom" },
            elements: { amount: { value: "1500" } }
          } : null)
        },
        preventDefault() {}
      });
      await flushMicrotasks(6);
      assert(
        globalThis.EGE.views.tutorCabinet.getWalletSummary().availableRub === 0 &&
        !hasNum(envStrict.elements.get("side-foot").innerHTML, "1 500 ₽"),
        "expected submitting bal-custom when acquiring is disabled not to mint fake wallet balance"
      );
      clickAction(envStrict, { a: "bal-close" });
      await flushMicrotasks(2);

      clickAction(envStrict, { a: "go", v: "teacher-agent" });
      await flushMicrotasks(10);
      clickAction(envStrict, { a: "ta-sub-open" });
      await flushMicrotasks(4);
      clickAction(envStrict, { a: "ta-sub-buy", plan: "start" });
      await flushMicrotasks(10);
      const strictTaHtml = envStrict.elements.get("main").innerHTML;
      assert(
        checkoutAttempts === 1 &&
        strictTaHtml.includes('id="ta-sub-modal"') &&
        !strictTaHtml.includes("Работает в РФ из браузера") &&
        !strictTaHtml.includes("Подключение вручную в Telegram") &&
        !strictTaHtml.includes("Подписка · Старт") &&
        (strictTaHtml.includes("Онлайн-оплата временно недоступна") || strictTaHtml.includes("эквайринг")),
        "expected ta-sub-buy when checkout returns 503 not to activate Start plan and to show error inline"
      );
    }

    // БЛОК 43: Регрессия полной логической изоляции режима «ИИ-пользователь» (Календарь, Общение, мини-чат, Баланс, ИИ и сохранение данных при обратном переключении в «Ученик»)
    {
      const aiUser = {
        id: 809,
        username: "ai_isolated_u",
        displayName: "Артём ИИ",
        role: "student",
        roles: ["student", "ai-user"],
        isAdmin: false
      };
      const aiBookings = [
        {
          id: "bk-ai-1",
          tutorId: "tut-sokolova",
          tutorName: "Анна Соколова",
          subjectName: "Английский язык",
          offerPrice: 2000,
          hour: "16:00",
          dow: 3,
          dayLabel: "Ср",
          status: "accepted",
          escrowStatus: "frozen",
          reserved: 500,
          reservedRub: 500,
          telemostUrl: "https://telemost.yandex.ru/j/809111222",
          createdAt: "2026-11-24T08:50:00Z"
        },
        {
          id: "bk-ai-2",
          tutorId: "tut-volkov",
          tutorName: "Дмитрий Волков",
          subjectName: "Физика",
          offerPrice: 1800,
          hour: "18:00",
          dow: 5,
          dayLabel: "Пт",
          status: "accepted",
          escrowStatus: "none",
          reserved: 0,
          reservedRub: 0,
          createdAt: "2026-11-24T08:40:00Z"
        }
      ];
      const aiThreads = [
        {
          threadId: "booking:bk-ai-1",
          bookingId: "bk-ai-1",
          tutorId: "tut-sokolova",
          counterpartName: "Анна Соколова",
          subjectName: "Английский язык",
          priceRub: 2000,
          slotLabel: "Ср, 16:00",
          dayLabel: "Ср",
          hour: "16:00",
          escrowStatus: "frozen",
          reservedRub: 500,
          status: "accepted",
          telemostUrl: "https://telemost.yandex.ru/j/809111222",
          lastMessage: "Привет!",
          lastSenderRole: "tutor",
          lastAt: "2026-11-24T09:00:00Z",
          unreadCount: 1,
          messageCount: 1
        }
      ];
      const envAiIso = installGlobals({
        host: { backend: true },
        fetch: async (url) => {
          const j = (obj, status = 200) => ({ ok: status >= 200 && status < 300, status, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: aiUser,
              ai: { enabled: true, provider: "mock" },
              demoMode: false,
              payments: { provider: "tbank", enabled: true, tbankEnabled: true },
              providers: { local: true, phone: true }
            });
          }
          if (url === "/api/docs") {
            return j({
              ok: true,
              docs: {
                profile: { name: "Артём ИИ", exists: true, workspaceMode: "ai", city: "Якутск" },
                market: { bookings: aiBookings, balance: 0, walletBalanceRub: 0, frozenRub: 20500 }
              }
            });
          }
          if (url === "/api/wallet") return j({ ok: true, wallet: { balanceRub: 0, frozenRub: 20500, savedCards: [], ledger: [] } });
          if (url === "/api/bookings?scope=student") return j({ ok: true, bookings: aiBookings });
          if (url.startsWith("/api/market/state")) {
            return j({
              ok: true,
              authenticated: true,
              wallet: { balanceRub: 0, frozenRub: 20500, savedCards: [], ledger: [] },
              bookings: aiBookings,
              contacts: {},
              disputes: [],
              tutors: buildTestServerTutors(2),
              leads: [],
              directions: [],
              reviewsSummary: {}
            });
          }
          if (url.startsWith("/api/chats/") && url.includes("/messages")) {
            return j({
              ok: true,
              threadId: "booking:bk-ai-1",
              messages: [
                {
                  id: "m-ai-1",
                  threadId: "booking:bk-ai-1",
                  bookingId: "bk-ai-1",
                  tutorId: "tut-sokolova",
                  senderRole: "tutor",
                  senderName: "Анна Соколова",
                  body: "Привет!",
                  attachments: [],
                  readByStudent: false,
                  readByTutor: true,
                  createdAt: "2026-11-24T09:00:00Z"
                }
              ]
            });
          }
          if (url.startsWith("/api/chats")) return j({ ok: true, unreadTotal: 1, threads: aiThreads });
          if (url.startsWith("/api/support/messages")) return j({ ok: true, threadId: "sup-ai-1", code: "SUP-AI-1", messages: [], unreadCount: 0 });
          if (url === "/api/teacher-agent/state") {
            return j({
              ok: true,
              plan: { id: "free", name: "Бесплатный" },
              subscription: { planId: "free", planName: "Бесплатный", status: "free", priceRub: 0 },
              plans: [],
              paymentsConfigured: true,
              courses: [{ id: "c-sql", title: "Базы данных" }],
              chatSessions: [],
              workSessions: [],
              workProjects: []
            });
          }
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(14);

      // 1. Календарь в режиме ai не показывает уроки, баннер «Нужно пополнить счёт … уже в резерве», заявки преподавателям и бейдж
      clickAction(envAiIso, { a: "go", v: "study" });
      await flushMicrotasks(6);
      const aiStudyHtml = envAiIso.elements.get("main").innerHTML;
      const aiSideHtml = envAiIso.elements.get("side-nav").innerHTML;
      assert(
        !aiStudyHtml.includes('id="study-billing-notice"') &&
        !aiStudyHtml.includes("Нужно пополнить счёт") &&
        !aiStudyHtml.includes("уже в резерве") &&
        !aiStudyHtml.includes('id="study-lead-card"') &&
        !aiStudyHtml.includes("Ищу преподавателя по предметам") &&
        !aiStudyHtml.includes("Мои уроки") &&
        !aiStudyHtml.includes("уроков") &&
        aiStudyHtml.includes("События и задачи") &&
        aiStudyHtml.includes("событий") &&
        !aiSideHtml.includes('<span style="flex:1">Календарь</span><span class="chip'),
        "expected AI-user calendar to hide lesson billing/reserve banner, lead card, and lesson counts/badge"
      );

      // 2. Общение: чаты сохраняются, но скрыты урок-бар, напоминания об уроке, отклики; в поддержке ИИ-чипсы
      clickAction(envAiIso, { a: "go", v: "home" });
      await flushMicrotasks(6);
      assert(envAiIso.elements.get("main").innerHTML.includes("Анна Соколова"), "expected existing chat threads to stay visible for AI user");
      clickAction(envAiIso, { a: "mc-open-thread", threadId: "booking:bk-ai-1", mcMode: "page" });
      await flushMicrotasks(6);
      const aiCommThreadHtml = envAiIso.elements.get("main").innerHTML;
      assert(
        !aiCommThreadHtml.includes("mc-lesson-bar") &&
        !aiCommThreadHtml.includes("Ближайший урок") &&
        !aiCommThreadHtml.includes("Напомнить об уроке") &&
        !aiCommThreadHtml.includes("Открыть профиль в «Откликах»") &&
        !aiCommThreadHtml.includes("comm-head-bid-btn"),
        "expected AI-user Общение thread to omit lesson bar, lesson reminder, and bid profile triggers"
      );
      clickAction(envAiIso, { a: "mc-open-thread", threadId: "support:vektor", mcMode: "page" });
      await flushMicrotasks(6);
      const aiSupportHtml = envAiIso.elements.get("main").innerHTML;
      assert(
        aiSupportHtml.includes("Вопрос по подписке ИИ") &&
        !aiSupportHtml.includes("Не работает видеозвонок"),
        "expected AI-user support thread to show AI quick replies instead of student video call chips"
      );

      // 4. Модалка баланса: без строки «В резерве:» и маркетплейс-текста про преподавателей
      clickAction(envAiIso, { a: "bal-open" });
      await flushMicrotasks(4);
      const aiBalHtml = envAiIso.elements.get("modal-root").innerHTML;
      assert(
        !aiBalHtml.includes("В резерве:") &&
        !aiBalHtml.includes("переводятся преподавателю") &&
        aiBalHtml.includes("Как работает пополнение счёта"),
        "expected AI-user balance modal to omit frozen escrow reserve and tutor escrow wording"
      );
      clickAction(envAiIso, { a: "bal-close" });
      await flushMicrotasks(2);

      // 5. ИИ-экран: заголовок «Вектор ИИ», среда по умолчанию Remote без вкладки/опции «Курсы»
      clickAction(envAiIso, { a: "go", v: "teacher-agent" });
      await flushMicrotasks(8);
      assert(
        envAiIso.elements.get("main").innerHTML.includes("Вектор ИИ") &&
        !envAiIso.elements.get("main").innerHTML.includes("Помощник преподавателя вуза"),
        "expected teacher-agent heading to show Вектор ИИ for AI user"
      );
      clickAction(envAiIso, { a: "ta-main-mode", mode: "work" });
      clickAction(envAiIso, { a: "ta-ctx-env-toggle" });
      clickAction(envAiIso, { a: "ta-project-form-toggle" });
      await flushMicrotasks(4);
      const aiWorkHtml = envAiIso.elements.get("main").innerHTML;
      const aiWorkSideHtml = envAiIso.elements.get("side-ta-slot").innerHTML;
      assert(
        aiWorkHtml.includes("Remote") &&
        aiWorkSideHtml.includes("Remote") &&
        !aiWorkHtml.includes('data-mode="courses"') &&
        !aiWorkSideHtml.includes('data-mode="courses"') &&
        !aiWorkSideHtml.includes("На какой курс опираться"),
        "expected AI-user work mode to default env to Remote without Курсы tab/option"
      );

      // 6. Переключение обратно в режим «Ученик»: бронирования, биллинг-баннер и заявка полностью сохранены
      clickAction(envAiIso, { a: "go", v: "profile" });
      clickAction(envAiIso, { a: "ws-mode-set", mode: "student" });
      clickAction(envAiIso, { a: "go", v: "study" });
      await flushMicrotasks(8);
      const stuRestoredStudyHtml = envAiIso.elements.get("main").innerHTML;
      assert(
        stuRestoredStudyHtml.includes('id="study-billing-notice"') &&
        stuRestoredStudyHtml.includes('id="study-lead-card"'),
        "expected switching back to student mode to restore study-billing-notice and study-lead-card intact"
      );

      // 3. Плавающий мини-чат при пустых диалогах у ИИ-пользователя не предлагает «Найти преподавателя»
      const envAiEmptyMini = installGlobals({
        host: { backend: true },
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") return j({ user: aiUser, demoMode: false, providers: { local: true } });
          if (url === "/api/docs") return j({ ok: true, docs: { profile: { name: "Артём ИИ", exists: true, workspaceMode: "ai" } } });
          if (url.startsWith("/api/market/state")) return j({ ok: true, authenticated: true, wallet: { balanceRub: 0, frozenRub: 0, savedCards: [], ledger: [] }, bookings: [], tutors: [], leads: [], directions: [], reviewsSummary: {} });
          if (url.startsWith("/api/chats")) return j({ ok: true, unreadTotal: 0, threads: [] });
          if (url.startsWith("/api/support/messages")) return j({ ok: true, threadId: "sup-ai-empty", code: "SUP-AI-2", messages: [], unreadCount: 0 });
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      clickAction(envAiEmptyMini, { a: "mc-toggle" });
      await flushMicrotasks(4);
      const aiMiniEmptyHtml = envAiEmptyMini.elements.get("mini-chat-dock").innerHTML;
      assert(
        aiMiniEmptyHtml.includes("Техподдержка") &&
        !aiMiniEmptyHtml.includes("Найти преподавателя") &&
        !aiMiniEmptyHtml.includes("Выберите преподавателя в «Поиске»"),
        "expected AI-user mini-chat dock not to show tutor search prompt"
      );
      envAiEmptyMini.emitDoc("input", { target: { id: "mc-search", value: "zzzz" } });
      await flushMicrotasks(2);
      const aiMiniSearchEmptyHtml = envAiEmptyMini.elements.get("mini-chat-dock").innerHTML;
      assert(
        aiMiniSearchEmptyHtml.includes("Диалогов пока нет") &&
        !aiMiniSearchEmptyHtml.includes("Найти преподавателя") &&
        !aiMiniSearchEmptyHtml.includes("Выберите преподавателя в «Поиске»"),
        "expected AI-user empty mini-chat box not to show tutor search prompt"
      );
    }

    // БЛОК 44: Поповер выбора модели — продвижение Claude Opus 5.5 («Рекомендуем»), фикс обрезанных точек и обновлённый футер подписки/квоты
    {
      const taCssTxt = readFileText("frontend/styles/teacher-agent.css");
      const taSubCssTxt = readFileText("frontend/styles/teacher-agent-sub.css");
      const optMainRule = /\.ta-model-opt-main\s*\{([^}]+)\}/.exec(taCssTxt);
      assert(
        optMainRule &&
        optMainRule[1].includes("overflow: visible") &&
        !optMainRule[1].includes("overflow: hidden"),
        "expected .ta-model-opt-main to use overflow: visible so dot glow halos are never clipped"
      );
      assert(
        taCssTxt.includes("mask-image:") &&
        taCssTxt.includes(".ta-model-badge.is-rec") &&
        taCssTxt.includes(".ta-model-opt-row") &&
        taCssTxt.includes(".ta-model-effort-trigger") &&
        taCssTxt.includes(".ta-effort-flyout") &&
        taSubCssTxt.includes(".ta-model-usage-ico") &&
        taSubCssTxt.includes(".ta-model-sub-act"),
        "expected model list fade mask, recommended badge, split reasoning flyout, and unified subscription/quota footer styles"
      );

      let subStateMode = "ultra";
      const runModelPopoverScenario = async (mode) => {
        subStateMode = mode;
        const isFree = mode === "free";
        const subObj = isFree
          ? { planId: "free", planName: "Бесплатный", status: "free", priceRub: 0 }
          : { planId: "ultra", planName: "Максимум", status: "active", priceRub: 9900, expiresAt: "2027-01-30T12:00:00Z" };
        const modelsArr = [
          { id: "gigachat3", name: "GigaChat 3", sub: "10B-A1.8B", badge: "Бесплатно", tone: "emerald", hasThinking: false, thinkingLevels: [], locked: false },
          { id: "claude-opus-5-5", name: "Claude Opus 5.5", sub: "Anthropic", badge: "Рекомендуем", tone: "amber", hasThinking: true, thinkingLevels: ["Low", "Medium", "High", "XHigh", "Max"], locked: isFree, requiredPlan: isFree ? "start" : "", requiredPlanLabel: isFree ? "Старт" : "" },
          { id: "claude-sonnet-5-5", name: "Claude Sonnet 5.5", sub: "Anthropic", badge: "", tone: "amber", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: isFree, requiredPlan: isFree ? "start" : "", requiredPlanLabel: isFree ? "Старт" : "" }
        ];
        const envPop = installGlobals({
          host: { backend: true },
          fetch: async (url) => {
            const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
            if (url === "/api/me") {
              return j({
                user: { id: 810, username: "pop_ui_u", displayName: "Игорь ИИ", role: "student", roles: ["student", "ai-user"] },
                ai: { enabled: true, provider: "mock" },
                providers: { local: true }
              });
            }
            if (url === "/api/docs") return j({ ok: true, docs: { profile: { name: "Игорь ИИ", exists: true, workspaceMode: "ai" } } });
            if (url === "/api/teacher-agent/state") {
              return j({
                ok: true,
                subscription: subObj,
                plan: { id: subObj.planId, name: subObj.planName },
                plans: [],
                paymentsConfigured: true,
                config: {
                  defaultModelId: "gigachat3",
                  availableModels: modelsArr
                },
                chatSessions: [],
                workSessions: [],
                workProjects: []
              });
            }
            return j({ ok: true });
          }
        });
        loadScripts(dataScripts);
        vmRun(readFileText("frontend/app.js"), "frontend/app.js");
        await flushMicrotasks(12);
        clickAction(envPop, { a: "go", v: "teacher-agent" });
        await flushMicrotasks(8);
        clickAction(envPop, { a: "ta-model-menu-toggle" });
        await flushMicrotasks(4);
        return envPop.elements.get("main").innerHTML;
      };

      const ultraPopHtml = await runModelPopoverScenario("ultra");
      const opusBtnMatch = /<button[^>]*data-model="claude-opus-5-5"[^>]*>[\s\S]*?<\/button>/.exec(ultraPopHtml);
      assert(
        opusBtnMatch &&
        opusBtnMatch[0].includes("ta-model-badge is-rec") &&
        opusBtnMatch[0].includes("Рекомендуем") &&
        ultraPopHtml.includes('data-a="ta-model-effort-open" data-model="claude-opus-5-5"') &&
        !ultraPopHtml.includes("ta-model-filter-row") &&
        !ultraPopHtml.includes('id="ta-model-search"') &&
        !ultraPopHtml.includes("Усилие") &&
        ultraPopHtml.includes("Подписка · Максимум") &&
        ultraPopHtml.includes("Активна до 30.01.2027") &&
        ultraPopHtml.includes('class="ta-model-sub-act"') &&
        ultraPopHtml.includes('class="ta-model-usage-ico"') &&
        !ultraPopHtml.includes('class="ta-model-buy-price"'),
        "expected ultra model popover to badge Claude Opus 5.5 as Рекомендуем, show reasoning trigger without filter/search or Усилие, and render unified subscription/quota footer"
      );

      const freePopHtml = await runModelPopoverScenario("free");
      const freeOpusMatch = /<button[^>]*data-model="claude-opus-5-5"[^>]*>[\s\S]*?<\/button>/.exec(freePopHtml);
      assert(
        freeOpusMatch &&
        freeOpusMatch[0].includes("ta-model-badge is-rec") &&
        freeOpusMatch[0].includes("Рекомендуем") &&
        !freePopHtml.includes('data-a="ta-model-effort-open"') &&
        !freePopHtml.includes("Усилие") &&
        freePopHtml.includes('class="ta-model-buy-price"') &&
        freePopHtml.includes("от 490 ₽"),
        "expected free plan model popover to still show Рекомендуем on locked Claude Opus 5.5 without reasoning trigger and price pill on Buy Subscription"
      );
      void subStateMode;
    }

    // БЛОК 45: Защита от бесконечного цикла GET /api/support/messages + ререндеров в «Общении» и стабильный переход на «ИИ»
    {
      let supportMsgCalls = 0;
      let chatsCalls = 0;
      const envCommLoop = installGlobals({
        host: { backend: true },
        hash: "#tutor-comm",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: { id: 811, username: "tutor_comm_loop_u", displayName: "Алексей П.", role: "tutor", roles: ["tutor"] },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (url === "/api/docs") return j({ ok: true, docs: { profile: { name: "Алексей П.", exists: true } } });
          if (String(url).startsWith("/api/support/messages")) {
            supportMsgCalls += 1;
            return j({
              ok: true,
              thread: { threadId: "support:vektor", code: "SUP-0004", unreadCount: 0 },
              messages: [{ id: 1, senderRole: "user", body: "Тест", createdAt: "2026-12-02T08:00:00Z" }]
            });
          }
          if (String(url).startsWith("/api/chats")) {
            chatsCalls += 1;
            return j({ ok: true, threads: [] });
          }
          if (url === "/api/teacher-agent/state") {
            return j({
              ok: true,
              subscription: { planId: "free", planName: "Бесплатный", status: "free", priceRub: 0 },
              config: { defaultModelId: "gigachat3", availableModels: [] },
              chatSessions: [],
              workSessions: [],
              workProjects: []
            });
          }
          return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(16);
      clickAction(envCommLoop, { a: "tc-comm-mode", v: "all" });
      await flushMicrotasks(16);
      assert(
        supportMsgCalls === 1 && chatsCalls === 1,
        `expected exactly 1 /api/support/messages call and 1 /api/chats call without infinite re-render storm (got support=${supportMsgCalls}, chats=${chatsCalls})`
      );
      clickAction(envCommLoop, { a: "go", v: "teacher-agent", fromNav: true });
      await flushMicrotasks(12);
      assert(
        envCommLoop.elements.get("main").innerHTML.includes('id="ta-workspace"'),
        "expected clicking ИИ after Общение to mount #ta-workspace cleanly"
      );
    }

    // БЛОК 46. Независимые параллельные потоки генерации в разных чатах (per-session activeTurns)
    {
      let resolveTurn1 = null;
      let resolveTurn2 = null;
      const sessionsDb = {
        "c-1": { id: "c-1", title: "Первый чат", messageCount: 2, updatedAt: "2026-12-02T08:00:00Z" },
        "c-2": { id: "c-2", title: "Второй чат", messageCount: 2, updatedAt: "2026-12-02T08:01:00Z" }
      };
      const msgsDb = {
        "c-1": [{ id: "m1", role: "user", content: "Старый 1" }, { id: "m2", role: "assistant", content: "Ответ 1" }],
        "c-2": [{ id: "m3", role: "user", content: "Старый 2" }, { id: "m4", role: "assistant", content: "Ответ 2" }]
      };
      const envMulti = installGlobals({
        host: { backend: true },
        hash: "#teacher-agent",
        fetch: async (url, opts) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          const u = String(url || "");
          if (u === "/api/me") {
            return j({
              user: { id: 812, username: "tutor_multi_chat", displayName: "Алексей П.", role: "tutor", roles: ["tutor"] },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (u === "/api/teacher-agent/state") {
            return j({
              ok: true,
              subscription: { planId: "pro", planName: "Про", status: "active", priceRub: 1990 },
              config: { defaultModelId: "gigachat3", availableModels: [{ id: "gigachat3", name: "GigaChat 3", unlocked: true }] },
              chatSessions: [sessionsDb["c-1"], sessionsDb["c-2"]],
              activeChatSessionId: "c-1",
              activeChatMessages: msgsDb["c-1"],
              workSessions: [],
              workProjects: []
            });
          }
          if (u === "/api/teacher-agent/chat-sessions/c-1" && (!opts || opts.method !== "POST")) {
            return j({ ok: true, session: sessionsDb["c-1"], messages: msgsDb["c-1"] });
          }
          if (u === "/api/teacher-agent/chat-sessions/c-2" && (!opts || opts.method !== "POST")) {
            return j({ ok: true, session: sessionsDb["c-2"], messages: msgsDb["c-2"] });
          }
          if (u === "/api/teacher-agent/chat-sessions/c-1/messages" && opts && opts.method === "POST") {
            return await new Promise((resolve) => {
              resolveTurn1 = (replyText) => {
                msgsDb["c-1"].push({ id: "u-c1", role: "user", content: "Вопрос в c-1" });
                msgsDb["c-1"].push({ id: "a-c1", role: "assistant", content: replyText });
                resolve(j({ ok: true, reply: replyText, session: sessionsDb["c-1"], messages: msgsDb["c-1"] }));
              };
            });
          }
          if (u === "/api/teacher-agent/chat-sessions/c-2/messages" && opts && opts.method === "POST") {
            return await new Promise((resolve) => {
              resolveTurn2 = (replyText) => {
                msgsDb["c-2"].push({ id: "u-c2", role: "user", content: "Вопрос в c-2" });
                msgsDb["c-2"].push({ id: "a-c2", role: "assistant", content: replyText });
                resolve(j({ ok: true, reply: replyText, session: sessionsDb["c-2"], messages: msgsDb["c-2"] }));
              };
            });
          }
          return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(20);
      const stM = globalThis.EGE._ta.state;
      assert(stM.activeChatSessionId === "c-1", "expected c-1 initially selected");

      // 1. Запускаем ответ в c-1 (без ReadableStream используется POST /messages)
      globalThis.EGE._ta.sendChat("Вопрос в c-1");
      await flushMicrotasks(4);
      assert(
        typeof resolveTurn1 === "function" &&
        stM.activeTurns &&
        stM.activeTurns["chat:c-1"] &&
        envMulti.elements.get("main").innerHTML.includes('id="ta-stop-btn"'),
        "expected c-1 turn active with Stop button while viewing c-1"
      );

      // 2. Переключаемся в c-2 пока c-1 генерирует — c-2 переключается мгновенно (оптимистично) и свободен!
      clickAction(envMulti, { a: "ta-select-session", id: "c-2" });
      assert(
        stM.activeChatSessionId === "c-2" && stM.chatNewBlank === false,
        "expected ta-select-session to switch activeChatSessionId synchronously before fetch resolves"
      );
      await flushMicrotasks(8);
      const hlCheck = globalThis.EGE.utils.richBlocks("```sql\nSELECT id, count(1) FROM users WHERE id = 42;\n```\n```python\ndef f(x):\n    return x + 1\n```");
      assert(
        hlCheck.includes('<span class="hl-kw">SELECT</span>') &&
        hlCheck.includes('<span class="hl-num">42</span>') &&
        hlCheck.includes('<span class="hl-kw">def</span>') &&
        hlCheck.includes('<span class="hl-fn">f</span>'),
        "expected sticky-regex highlightCodeHTML to highlight SQL and Python code accurately"
      );
      const htmlInC2 = envMulti.elements.get("main").innerHTML;
      const sideInC2 = envMulti.elements.get("side-ta-slot").innerHTML;
      assert(
        stM.activeChatSessionId === "c-2" &&
        !htmlInC2.includes('id="ta-stop-btn"') &&
        !htmlInC2.includes("is-queue-send") &&
        htmlInC2.includes('aria-label="Отправить"') &&
        sideInC2.includes('data-drag-id="c-1"') &&
        sideInC2.includes('class="ta-rail-dots-loader"'),
        "expected switching to c-2 to hide Stop button, keep Send ready, and keep thinking dots on c-1 only"
      );

      // 3. В c-2 сразу отправляется параллельный запрос (а не попадает в очередь из-за c-1)
      globalThis.EGE._ta.sendChat("Вопрос в c-2");
      await flushMicrotasks(4);
      assert(
        typeof resolveTurn2 === "function" &&
        stM.activeTurns["chat:c-1"] &&
        stM.activeTurns["chat:c-2"] &&
        (!stM.queuedBySession || !(stM.queuedBySession["chat:c-2"] || []).length),
        "expected c-2 to send concurrently rather than queuing behind c-1"
      );

      // 4. Повторная отправка в c-2 во время собственного ответа c-2 уже ставится в очередь c-2
      globalThis.EGE._ta.sendChat("Очередь внутри c-2");
      await flushMicrotasks(4);
      assert(
        stM.queuedBySession &&
        Array.isArray(stM.queuedBySession["chat:c-2"]) &&
        stM.queuedBySession["chat:c-2"].length === 1,
        "expected second message inside same busy chat c-2 to queue"
      );

      // 5. Кнопка + Новый чат открывает чистый свободный композер без Stop
      clickAction(envMulti, { a: "ta-new-session" });
      await flushMicrotasks(4);
      const htmlNewBlank = envMulti.elements.get("main").innerHTML;
      assert(
        stM.chatNewBlank === true &&
        !htmlNewBlank.includes('id="ta-stop-btn"') &&
        !htmlNewBlank.includes("is-queue-send"),
        "expected + Новый чат to remain clean and not inherit busy state from c-1 or c-2"
      );

      // Возвращаемся в c-2; c-1 завершается в фоне -> ставится unread dot на c-1, а c-2 не затирается!
      clickAction(envMulti, { a: "ta-select-session", id: "c-2" });
      await flushMicrotasks(8);
      resolveTurn1("Финал для c-1");
      await flushMicrotasks(12);
      assert(
        stM.activeChatSessionId === "c-2" &&
        !stM.activeTurns["chat:c-1"] &&
        Boolean(stM.activeTurns["chat:c-2"]) &&
        Boolean(stM.unreadSessions && stM.unreadSessions["c-1"]) &&
        !stM.chatMessages.some((m) => String(m.content || "").includes("Финал для c-1")),
        "expected finishing background c-1 while viewing c-2 to mark c-1 unread without overwriting c-2"
      );

      // Очистим очередь c-2 перед финализацией c-2, чтобы не зависнуть на незамоканном 3-м запросе, и завершим c-2
      stM.queuedBySession["chat:c-2"] = [];
      resolveTurn2("Финал для c-2");
      await flushMicrotasks(12);
      assert(
        !stM.activeTurns["chat:c-2"] &&
        stM.busy === false &&
        stM.chatMessages.some((m) => String(m.content || "").includes("Финал для c-2")),
        "expected finishing c-2 while viewing c-2 to render reply and clear busy state"
      );
    }

    // БЛОК 46b. SSE-стриминг (canStreamTurn === true): очистка streamMsg, #ta-stop-btn и выход по event: done при открытом Keep-Alive потоке
    {
      const prevReadableStreamDesc = Object.getOwnPropertyDescriptor(globalThis, "ReadableStream");
      try {
        const enc = new TextEncoder();
        const createSseController = () => {
          const queue = [];
          let waiter = null;
          let cancelled = false;
          let closed = false;
          return {
            get cancelled() { return cancelled; },
            push(eventName, payloadObj) {
              const chunk = enc.encode(`event: ${eventName}\ndata: ${JSON.stringify(payloadObj)}\n\n`);
              if (waiter) {
                const w = waiter;
                waiter = null;
                w({ value: chunk, done: false });
              } else {
                queue.push(chunk);
              }
            },
            close() {
              closed = true;
              if (waiter) {
                const w = waiter;
                waiter = null;
                w({ value: undefined, done: true });
              }
            },
            response: {
              ok: true,
              status: 200,
              headers: { get: (k) => (String(k).toLowerCase() === "content-type" ? "text/event-stream; charset=utf-8" : "") },
              body: {
                getReader() {
                  return {
                    cancel() {
                      cancelled = true;
                      return Promise.resolve();
                    },
                    read() {
                      if (queue.length) {
                        return Promise.resolve({ value: queue.shift(), done: false });
                      }
                      if (closed || cancelled) {
                        return Promise.resolve({ value: undefined, done: true });
                      }
                      return new Promise((resolve) => {
                        waiter = resolve;
                      });
                    }
                  };
                }
              }
            }
          };
        };

        const streamCtrls = { "c-1": [], "c-2": [], "new": [] };
        const sessionsDb = {
          "c-1": { id: "c-1", title: "Стрим чат 1", messageCount: 2, updatedAt: "2026-12-03T06:00:00Z" },
          "c-2": { id: "c-2", title: "Стрим чат 2", messageCount: 2, updatedAt: "2026-12-03T06:01:00Z" }
        };
        const msgsDb = {
          "c-1": [{ id: "m1", role: "user", content: "Старый 1" }, { id: "m2", role: "assistant", content: "Ответ 1" }],
          "c-2": [{ id: "m3", role: "user", content: "Старый 2" }, { id: "m4", role: "assistant", content: "Ответ 2" }]
        };
        let stateActiveSid = "c-1";

        const envStream = installGlobals({
          host: { backend: true },
          hash: "#teacher-agent",
          fetch: async (url, opts) => {
            const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
            const u = String(url || "");
            if (u === "/api/me") {
              return j({
                user: { id: 813, username: "tutor_stream_check", displayName: "Алексей С.", role: "tutor", roles: ["tutor"] },
                ai: { enabled: true, provider: "mock" },
                providers: { local: true }
              });
            }
            if (u === "/api/teacher-agent/state") {
              const curMsgs = msgsDb[stateActiveSid] || [];
              return j({
                ok: true,
                subscription: { planId: "pro", planName: "Про", status: "active", priceRub: 1990 },
                config: { defaultModelId: "gigachat3", availableModels: [{ id: "gigachat3", name: "GigaChat 3", unlocked: true }] },
                chatSessions: Object.values(sessionsDb),
                activeChatSessionId: stateActiveSid,
                activeChatMessages: curMsgs,
                workSessions: [],
                workProjects: []
              });
            }
            const getSessMatch = /^\/api\/teacher-agent\/chat-sessions\/([^/?]+)$/.exec(u);
            if (getSessMatch && (!opts || opts.method !== "POST")) {
              const gSid = decodeURIComponent(getSessMatch[1]);
              stateActiveSid = gSid;
              return j({ ok: true, session: sessionsDb[gSid], messages: msgsDb[gSid] || [] });
            }
            const streamMatch = /^\/api\/teacher-agent\/chat-sessions\/([^/?]+)\/messages\/stream$/.exec(u);
            if (streamMatch && opts && opts.method === "POST") {
              const sKey = decodeURIComponent(streamMatch[1]);
              const ctrl = createSseController();
              (streamCtrls[sKey] || (streamCtrls[sKey] = [])).push(ctrl);
              return ctrl.response;
            }
            return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
          }
        });
        envStream.elements.set("ta-stream-msg-body", { innerHTML: "", tagName: "DIV" });
        Object.defineProperty(globalThis, "ReadableStream", {
          value: function ReadableStream() {},
          configurable: true,
          writable: true,
          enumerable: true
        });

        loadScripts(dataScripts);
        vmRun(readFileText("frontend/app.js"), "frontend/app.js");
        await flushMicrotasks(20);

        const taStream = globalThis.EGE._ta;
        const stStream = taStream.state;
        assert(stStream.activeChatSessionId === "c-1", "expected c-1 selected in SSE test");

        // 1. Одиночный SSE-ответ: открытый Keep-Alive stream (close() не вызывается) -> после event: done всё очищается мгновенно
        taStream.sendChat("фывфывфыв");
        await flushMicrotasks(6);
        const ctrl1 = streamCtrls["c-1"][0];
        assert(
          Boolean(ctrl1) &&
          Boolean(stStream.activeTurns && stStream.activeTurns["chat:c-1"]) &&
          Boolean(stStream.streamMsg && stStream.streamMsg._turnOwned),
          "expected active _turnOwned SSE turn on c-1"
        );
        ctrl1.push("status", { sessionId: "c-1", stage: "answering", label: "Формирую ответ…" });
        ctrl1.push("delta", { text: "Вижу случайные символы." });
        await flushMicrotasks(6);
        taStream.renderApp();
        await flushMicrotasks(2);
        const midHtml1 = envStream.elements.get("main").innerHTML;
        const liveBody1 = envStream.elements.get("ta-stream-msg-body").innerHTML;
        assert(
          midHtml1.includes('id="ta-stream-msg"') &&
          midHtml1.includes("ta-stream-caret") &&
          midHtml1.includes('id="ta-stop-btn"') &&
          liveBody1.includes("Вижу случайные символы.") &&
          liveBody1.includes("ta-stream-caret"),
          "expected live stream bubble, caret, and #ta-stop-btn while SSE delta streams"
        );

        const doneReply1 = "Вижу случайные символы. Напишите задачу.";
        msgsDb["c-1"].push({ id: "u-s1", role: "user", content: "фывфывфыв" });
        msgsDb["c-1"].push({ id: "a-s1", role: "assistant", content: doneReply1 });
        sessionsDb["c-1"].messageCount = 4;
        // Намеренно НЕ вызываем ctrl1.close(), проверяя ранний выход по event: done
        ctrl1.push("done", { ok: true, reply: doneReply1, session: sessionsDb["c-1"], messages: msgsDb["c-1"] });
        await flushMicrotasks(16);

        const afterHtml1 = envStream.elements.get("main").innerHTML;
        assert(
          ctrl1.cancelled === true &&
          Object.keys(stStream.activeTurns || {}).length === 0 &&
          stStream.streamMsg === null &&
          stStream.busy === false &&
          taStream.isSessionBusy("chat", "c-1") === false &&
          taStream.getActiveStreamMsg("chat", "c-1") === null &&
          !afterHtml1.includes('id="ta-stream-msg"') &&
          !afterHtml1.includes("ta-stream-caret") &&
          !afterHtml1.includes('id="ta-stop-btn"') &&
          afterHtml1.split(doneReply1).length - 1 === 1,
          "expected event: done to cancel open stream reader, clear state.streamMsg/#ta-stop-btn, and render reply once"
        );

        // Повторное сообщение сразу уходит в новый поток, а не зависает в очереди
        taStream.sendChat("Второй вопрос в c-1");
        await flushMicrotasks(6);
        const ctrl1Follow = streamCtrls["c-1"][1];
        assert(
          Boolean(ctrl1Follow) &&
          !(stStream.queuedBySession && (stStream.queuedBySession["chat:c-1"] || []).length),
          "expected follow-up message after SSE completion to start immediately instead of queuing"
        );
        const doneReply1b = "Второй ответ готов.";
        msgsDb["c-1"].push({ id: "u-s1b", role: "user", content: "Второй вопрос в c-1" });
        msgsDb["c-1"].push({ id: "a-s1b", role: "assistant", content: doneReply1b });
        sessionsDb["c-1"].messageCount = 6;
        ctrl1Follow.push("done", { ok: true, reply: doneReply1b, session: sessionsDb["c-1"], messages: msgsDb["c-1"] });
        await flushMicrotasks(16);
        assert(
          ctrl1Follow.cancelled === true &&
          stStream.streamMsg === null &&
          stStream.busy === false,
          "expected follow-up SSE turn to finish and clear stream state cleanly"
        );

        // 2. Миграция сессии "new" -> "c-new-1" через event: status и чистое завершение по event: done
        clickAction(envStream, { a: "ta-new-session" });
        await flushMicrotasks(4);
        taStream.sendChat("Новый вопрос");
        await flushMicrotasks(6);
        const ctrlNew = streamCtrls["new"][0];
        assert(Boolean(ctrlNew) && Boolean(stStream.activeTurns["chat:new"]), "expected pending chat:new SSE turn");
        sessionsDb["c-new-1"] = { id: "c-new-1", title: "Новый вопрос", messageCount: 2, updatedAt: "2026-12-03T06:05:00Z" };
        msgsDb["c-new-1"] = [{ id: "u-n1", role: "user", content: "Новый вопрос" }];
        ctrlNew.push("status", { sessionId: "c-new-1", stage: "answering", label: "Формирую ответ…" });
        ctrlNew.push("delta", { text: "Ответ " });
        await flushMicrotasks(8);
        taStream.renderApp();
        await flushMicrotasks(2);
        const newMidHtml = envStream.elements.get("main").innerHTML;
        assert(
          stStream.activeChatSessionId === "c-new-1" &&
          Boolean(stStream.activeTurns["chat:c-new-1"]) &&
          !stStream.activeTurns["chat:new"] &&
          stStream.streamMsg &&
          stStream.streamMsg.sessionId === "c-new-1" &&
          newMidHtml.includes('id="ta-stream-msg"') &&
          newMidHtml.includes('id="ta-stop-btn"'),
          "expected new session SSE migration via status to preserve mirrored streamMsg and #ta-stop-btn"
        );
        const newDoneReply = "Ответ в новом чате";
        msgsDb["c-new-1"].push({ id: "a-n1", role: "assistant", content: newDoneReply });
        stateActiveSid = "c-new-1";
        ctrlNew.push("done", { ok: true, reply: newDoneReply, session: sessionsDb["c-new-1"], messages: msgsDb["c-new-1"] });
        await flushMicrotasks(16);
        const newDoneHtml = envStream.elements.get("main").innerHTML;
        assert(
          ctrlNew.cancelled === true &&
          stStream.streamMsg === null &&
          stStream.busy === false &&
          Object.keys(stStream.activeTurns || {}).length === 0 &&
          !newDoneHtml.includes('id="ta-stream-msg"') &&
          !newDoneHtml.includes('id="ta-stop-btn"') &&
          newDoneHtml.split(newDoneReply).length - 1 === 1,
          "expected migrated new session SSE turn to clear streamMsg and #ta-stop-btn on done"
        );

        // 3. Два одновременных SSE-потока (c-1 и c-2): завершение c-2 очищает c-2, не ломая живой стрим c-1
        clickAction(envStream, { a: "ta-select-session", id: "c-1" });
        await flushMicrotasks(8);
        taStream.sendChat("Стрим 1");
        await flushMicrotasks(6);
        const ctrlConc1 = streamCtrls["c-1"][2];
        ctrlConc1.push("status", { sessionId: "c-1", stage: "answering", label: "Формирую ответ…" });
        ctrlConc1.push("delta", { text: "Поток первый..." });
        await flushMicrotasks(6);

        clickAction(envStream, { a: "ta-select-session", id: "c-2" });
        await flushMicrotasks(8);
        taStream.sendChat("Стрим 2");
        await flushMicrotasks(6);
        const ctrlConc2 = streamCtrls["c-2"][0];
        ctrlConc2.push("status", { sessionId: "c-2", stage: "answering", label: "Формирую ответ…" });
        ctrlConc2.push("delta", { text: "Поток второй..." });
        await flushMicrotasks(6);

        const conc2Reply = "Итог второго потока.";
        msgsDb["c-2"].push({ id: "u-c2s", role: "user", content: "Стрим 2" });
        msgsDb["c-2"].push({ id: "a-c2s", role: "assistant", content: conc2Reply });
        ctrlConc2.push("done", { ok: true, reply: conc2Reply, session: sessionsDb["c-2"], messages: msgsDb["c-2"] });
        await flushMicrotasks(16);

        const conc2DoneHtml = envStream.elements.get("main").innerHTML;
        assert(
          ctrlConc2.cancelled === true &&
          taStream.isSessionBusy("chat", "c-2") === false &&
          taStream.getActiveStreamMsg("chat", "c-2") === null &&
          stStream.streamMsg === null &&
          !conc2DoneHtml.includes('id="ta-stream-msg"') &&
          !conc2DoneHtml.includes('id="ta-stop-btn"') &&
          conc2DoneHtml.split(conc2Reply).length - 1 === 1,
          "expected finishing c-2 SSE turn to immediately clear #ta-stream-msg and #ta-stop-btn while c-1 keeps streaming"
        );

        clickAction(envStream, { a: "ta-select-session", id: "c-1" });
        await flushMicrotasks(8);
        const backToC1Html = envStream.elements.get("main").innerHTML;
        assert(
          taStream.isSessionBusy("chat", "c-1") === true &&
          stStream.streamMsg &&
          stStream.streamMsg.sessionId === "c-1" &&
          backToC1Html.includes('id="ta-stream-msg"') &&
          backToC1Html.includes("Поток первый...") &&
          backToC1Html.includes('id="ta-stop-btn"'),
          "expected switching back to active c-1 to show c-1 live SSE bubble and #ta-stop-btn"
        );

        const conc1Reply = "Итог первого потока.";
        msgsDb["c-1"].push({ id: "u-c1s", role: "user", content: "Стрим 1" });
        msgsDb["c-1"].push({ id: "a-c1s", role: "assistant", content: conc1Reply });
        ctrlConc1.push("done", { ok: true, reply: conc1Reply, session: sessionsDb["c-1"], messages: msgsDb["c-1"] });
        await flushMicrotasks(16);
        const conc1DoneHtml = envStream.elements.get("main").innerHTML;
        assert(
          ctrlConc1.cancelled === true &&
          Object.keys(stStream.activeTurns || {}).length === 0 &&
          stStream.streamMsg === null &&
          stStream.busy === false &&
          !conc1DoneHtml.includes('id="ta-stream-msg"') &&
          !conc1DoneHtml.includes('id="ta-stop-btn"') &&
          conc1DoneHtml.split(conc1Reply).length - 1 === 1,
          "expected finishing remaining c-1 SSE turn to clear all streaming state"
        );
      } finally {
        if (prevReadableStreamDesc) {
          Object.defineProperty(globalThis, "ReadableStream", prevReadableStreamDesc);
        } else {
          try { delete globalThis.ReadableStream; } catch (_e) {}
        }
      }
    }

    // БЛОК 47: Динамический каталог моделей (провайдеры Claude/Gemini/ChatGPT/DeepSeek, поиск, авто-фолбэк, 0 моделей и админ-панель)
    {
      const dynamicCatalog10 = [
        { id: "gigachat3", name: "GigaChat 3", sub: "10B", provider: "gigachat", badge: "Бесплатно", tone: "confirm", hasThinking: false, thinkingLevels: [], locked: false },
        { id: "claude-opus-4-6", name: "Claude Opus 4.6", sub: "Flagship", provider: "anthropic", badge: "Рекомендуем", recommended: true, tone: "rose", hasThinking: true, thinkingLevels: ["Low", "Medium", "High", "Extra High"], locked: false },
        { id: "claude-sonnet-4-6", name: "Claude Sonnet 4.6", sub: "Claude", provider: "anthropic", badge: "", tone: "gold", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: false },
        { id: "gemini-2.5-pro", name: "Gemini 2.5 Pro", sub: "Gemini", provider: "gemini", badge: "New", tone: "indigo", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: false },
        { id: "gemini-2.5-flash", name: "Gemini 2.5 Flash", sub: "Gemini", provider: "gemini", badge: "", tone: "sky", hasThinking: false, thinkingLevels: [], locked: false },
        { id: "gpt-5", name: "GPT-5", sub: "OpenAI", provider: "openai", badge: "", tone: "accent", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: false },
        { id: "gpt-5-mini", name: "GPT-5 Mini", sub: "OpenAI", provider: "openai", badge: "", tone: "accent", hasThinking: false, thinkingLevels: [], locked: false },
        { id: "o3-pro", name: "o3 Pro", sub: "OpenAI", provider: "openai", badge: "", tone: "pro", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: false },
        { id: "deepseek-r1", name: "DeepSeek R1", sub: "DeepSeek", provider: "deepseek", badge: "", tone: "sky", hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], locked: false },
        { id: "deepseek-chat", name: "DeepSeek V3", sub: "DeepSeek", provider: "deepseek", badge: "", tone: "sky", hasThinking: false, thinkingLevels: [], locked: false }
      ];
      let liveModelsMode = "full10";
      const envDyn = installGlobals({
        host: { backend: true },
        hash: "#teacher-agent",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          const u = String(url || "");
          if (u === "/api/me") {
            return j({
              user: { id: 901, username: "dyn_ui_tutor", displayName: "Динамик", role: "tutor", roles: ["tutor"] },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (u === "/api/teacher-agent/state") {
            return j({
              ok: true,
              subscription: { planId: "pro", planName: "Про", status: "active", priceRub: 1990 },
              config: {
                defaultModelId: "gigachat3",
                modelsCatalogManaged: true,
                availableModels: dynamicCatalog10
              },
              chatSessions: [{ id: "cd-1", title: "Тест моделей", messageCount: 0, updatedAt: "2026-12-02T10:00:00Z" }],
              activeChatSessionId: "cd-1",
              activeChatMessages: [],
              workSessions: [],
              workProjects: []
            });
          }
          if (u === "/api/teacher-agent/models") {
            if (liveModelsMode === "removed_opus") {
              return j({
                ok: true,
                defaultModelId: "gemini-2.5-pro",
                modelsCatalogManaged: true,
                availableModels: dynamicCatalog10.filter((m) => m.id !== "claude-opus-4-6")
              });
            }
            if (liveModelsMode === "empty") {
              return j({
                ok: true,
                defaultModelId: "",
                modelsCatalogManaged: true,
                availableModels: []
              });
            }
            return j({
              ok: true,
              defaultModelId: "gigachat3",
              modelsCatalogManaged: true,
              availableModels: dynamicCatalog10
            });
          }
          return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(20);
      const stDyn = globalThis.EGE._ta.state;

      // Открываем поповер с 10 моделями -> все 10 моделей видны напрямую, без фильтров и строки поиска
      clickAction(envDyn, { a: "ta-model-menu-toggle" });
      await flushMicrotasks(8);
      const pop10Html = envDyn.elements.get("main").innerHTML;
      assert(
        !pop10Html.includes("ta-model-filter-row") &&
        !pop10Html.includes('id="ta-model-search"') &&
        !pop10Html.includes("Найти модель") &&
        pop10Html.includes("Claude Opus 4.6") &&
        pop10Html.includes("Gemini 2.5 Pro") &&
        pop10Html.includes("GPT-5") &&
        pop10Html.includes("o3 Pro"),
        "expected dynamic model popover with 10+ models to show full list directly without provider filter pills or search input"
      );

      // Выбираем claude-opus-4-6, затем удаляем её на сервере и заново открываем поповер -> авто-фолбэк на gemini-2.5-pro
      clickAction(envDyn, { a: "ta-model-pick", model: "claude-opus-4-6" });
      await flushMicrotasks(4);
      assert(stDyn.selectedModel === "claude-opus-4-6", "expected claude-opus-4-6 to become selectedModel");
      liveModelsMode = "removed_opus";
      stDyn.modelsLastFetchedAt = 0;
      clickAction(envDyn, { a: "ta-model-menu-toggle" });
      await flushMicrotasks(12);
      assert(
        stDyn.selectedModel === "gemini-2.5-pro",
        `expected removed selected model to auto-fallback to defaultModelId gemini-2.5-pro, got ${stDyn.selectedModel}`
      );

      // Когда админ отключает ВСЕ модели -> UI показывает заглушку без падения
      liveModelsMode = "empty";
      stDyn.modelMenuOpen = false;
      stDyn.modelsLastFetchedAt = 0;
      clickAction(envDyn, { a: "ta-model-menu-toggle" });
      await flushMicrotasks(12);
      const emptyCatalogHtml = envDyn.elements.get("main").innerHTML;
      assert(
        stDyn.selectedModel === "" &&
        emptyCatalogHtml.includes("Нет активных моделей") &&
        emptyCatalogHtml.includes('class="ta-model-empty"'),
        "expected empty managed catalog to render safe empty placeholder with no crash"
      );

      // Проверяем админ-панель: подвкладка «Каталог моделей» + «Лимиты тарифов» без claude-opus-5-5
      let upsertCalls = [];
      let toggleCalls = [];
      let syncCalls = [];
      let pricePostUrls = [];
      const admModelCatalog = [
        {
          id: "gigachat3",
          name: "GigaChat 3",
          apiModel: "ai-sage/GigaChat3-10B-A1.8B",
          provider: "gigachat",
          providerLabel: "GigaChat",
          tone: "emerald",
          requiredPlan: "free",
          thinkingLevels: [],
          contextWindow: 128000,
          enabled: true,
          recommended: false,
          isDefault: false,
          builtIn: true,
          source: "env"
        },
        {
          id: "claude-opus-4-6",
          name: "Claude Opus 4.6",
          apiModel: "claude-opus-4-6",
          provider: "anthropic",
          providerLabel: "Anthropic (Claude)",
          tone: "rose",
          requiredPlan: "pro",
          thinkingLevels: ["Low", "Medium", "High", "XHigh", "Max"],
          defaultEffort: "High",
          contextWindow: 200000,
          enabled: true,
          recommended: true,
          isDefault: true,
          builtIn: false,
          source: "admin",
          channelCount: 0,
          vaultKeyCount: 0
        },
        {
          id: "anthropic/claude-sonnet-4.6",
          name: "Claude Sonnet 4.6",
          apiModel: "anthropic/claude-sonnet-4.6",
          provider: "anthropic",
          providerLabel: "Anthropic (Claude)",
          tone: "amber",
          requiredPlan: "start",
          thinkingLevels: ["Low", "Medium", "High", "XHigh"],
          defaultEffort: "Medium",
          contextWindow: 200000,
          enabled: true,
          recommended: false,
          isDefault: false,
          builtIn: false,
          source: "admin",
          channelCount: 0,
          vaultKeyCount: 0
        }
      ];
      const envAdmDyn = installGlobals({
        host: { backend: true, site: "admin" },
        fetch: async (url, opts) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          const u = String(url || "");
          if (u === "/api/me") {
            return j({
              user: { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin", authProvider: "telegram" },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (u === "/api/docs") {
            return j({ docs: {} });
          }
          if (u === "/api/admin/auth/status") {
            return j({ ok: true, authenticated: true, authMode: "admin_session", phone: "+79990001122", user: { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin" } });
          }
          if (u === "/api/admin/overview") {
            return j({ ok: true, kpi: {}, finance: {}, system: {} });
          }
          if (u.startsWith("/api/admin/ai-analytics")) {
            return j({
              ok: true,
              window: "24h",
              modelFilter: "all",
              usdRubRate: 95,
              summary: { totalCalls: 0, successCalls: 0, errorCalls: 0, rateLimitedCalls: 0, successRatePct: 100, totalCostUsd: 0, totalCostRub: 0, totalTokens: 0, inputTokens: 0, cacheReadTokens: 0, cacheWriteTokens: 0, outputTokens: 0, cacheHitPct: 0, avgRpm: 0, peakRpm: 0, avgTpm: 0, avgTokensPerCall: 0 },
              dailyBurn: { avgDailyCostUsd: 0, avgDailyCostRub: 0, ewmaDailyCostUsd: 0, ewmaDailyCostRub: 0, projectedMonthlyUsd: 0, projectedMonthlyRub: 0, todayCostUsd: 0, todayCostRub: 0, cacheSavedUsd: 0, cacheSavedRub: 0, spanDays: 1, byDay: [] },
              smartKeyCapacity: {
                totalKeys: 3,
                availableKeys: 2,
                availabilityPct: 66.7,
                effectiveAvailableKeys: 2,
                effectiveAvailabilityPct: 66.7,
                byModel: [{ model: "claude-opus-4-6", availableKeys: 2, totalKeys: 3 }],
                slots: [],
                unusedKeys: []
              },
              gateway: { enabled: true, newApiOk: true, telemetry: {} },
              performanceByModel: [],
              timeSeries: { buckets: [], models: [] },
              userAnalytics: [],
              availableModels: ["gigachat3", "claude-opus-4-6", "anthropic/claude-sonnet-4.6"],
              defaultModelId: "claude-opus-4-6",
              usdRubRate: 83.0426,
              pricingSettings: { discountPct: 0, discountMultiplier: 1, usdRubRate: 83.0426, defaultUsdRubRate: 95, rateMode: "cbr", rateSource: "cbr", cbrUsdRubRate: 83.0426, cbrRateDate: "03.12.2026", isCustom: false },
              modelCatalog: admModelCatalog,
              planLimits: [
                { planId: "free", name: "Бесплатный", priceRub: 0, priceFormatted: "0 ₽", quotaMultiplier: "1×", has5hLimit: false, weeklyUsagePct: 0, window5hPct: 0, baseWeeklyNormRub: 0, discountedWeeklyNormRub: 0, limit5hRub: 0, limit7dRub: 0, limit5hUsd: 0, limit7dUsd: 0, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 0, limit7dRub: 0 } },
                { planId: "start", name: "Старт", priceRub: 490, priceFormatted: "490 ₽", quotaMultiplier: "1×", has5hLimit: true, weeklyUsagePct: 100, window5hPct: 20, baseWeeklyNormRub: 122.5, discountedWeeklyNormRub: 122.5, limit5hRub: 24.5, limit7dRub: 122.5, limit5hUsd: 0.3, limit7dUsd: 1.48, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 24.5, limit7dRub: 122.5 } },
                { planId: "pro", name: "Про", priceRub: 1990, priceFormatted: "1 990 ₽", quotaMultiplier: "5×", has5hLimit: true, weeklyUsagePct: 100, window5hPct: 20, baseWeeklyNormRub: 497.5, discountedWeeklyNormRub: 497.5, limit5hRub: 99.5, limit7dRub: 497.5, limit5hUsd: 1.2, limit7dUsd: 5.99, usePercentMode: true, isCustom: false, defaults: { limit5hRub: 99.5, limit7dRub: 497.5 } }
              ],
              modelPrices: [
                { modelId: "gigachat3", name: "GigaChat 3", provider: "GigaChat", requiredPlan: "free", requiredPlanName: "Бесплатный", priceCurrency: "usd", inputRub: 0, cacheReadRub: 0, outputRub: 0, defaultInputRub: 0, defaultCacheReadRub: 0, defaultOutputRub: 0, inputUsd: 0, cacheReadUsd: 0, outputUsd: 0, defaultInputUsd: 0, defaultCacheReadUsd: 0, defaultOutputUsd: 0, isCustom: false },
                { modelId: "claude-opus-4-6", name: "Claude Opus 4.6", provider: "Anthropic", requiredPlan: "pro", requiredPlanName: "Про", priceCurrency: "usd", inputRub: 332.17, cacheReadRub: 16.61, outputRub: 1660.85, defaultInputRub: 332.17, defaultCacheReadRub: 16.61, defaultOutputRub: 1660.85, inputUsd: 4, cacheReadUsd: 0.2, outputUsd: 20, defaultInputUsd: 4, defaultCacheReadUsd: 0.2, defaultOutputUsd: 20, isCustom: false },
                { modelId: "anthropic/claude-sonnet-4.6", name: "Claude Sonnet 4.6", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", priceCurrency: "usd", inputRub: 244.98, cacheReadRub: 24.08, outputRub: 1224.05, defaultInputRub: 244.98, defaultCacheReadRub: 24.08, defaultOutputRub: 1224.05, inputUsd: 2.95, cacheReadUsd: 0.29, outputUsd: 14.74, defaultInputUsd: 2.95, defaultCacheReadUsd: 0.29, defaultOutputUsd: 14.74, isCustom: false }
              ]
            });
          }
          if (u === "/api/admin/ai-models/toggle" && opts && opts.method === "POST") {
            const payload = JSON.parse(opts.body || "{}");
            toggleCalls.push(payload);
            return j({ ok: true, items: admModelCatalog, defaultModelId: "claude-opus-4-6" });
          }
          if (u === "/api/admin/ai-models/sync" && opts && opts.method === "POST") {
            const payload = JSON.parse(opts.body || "{}");
            syncCalls.push(payload);
            return j({ ok: true, added: [], items: admModelCatalog, defaultModelId: "claude-opus-4-6" });
          }
          if (u === "/api/admin/ai-models" && opts && opts.method === "POST") {
            const payload = JSON.parse(opts.body || "{}");
            upsertCalls.push(payload);
            return j({ ok: true, items: admModelCatalog, defaultModelId: "claude-opus-4-6" });
          }
          if (u.startsWith("/api/admin/model-prices/") && opts && opts.method === "POST") {
            pricePostUrls.push(u);
            return j({
              ok: true,
              items: [
                { modelId: "gigachat3", name: "GigaChat 3", provider: "GigaChat", requiredPlan: "free", requiredPlanName: "Бесплатный", inputRub: 0, cacheReadRub: 0, outputRub: 0, defaultInputRub: 0, defaultCacheReadRub: 0, defaultOutputRub: 0, isCustom: false },
                { modelId: "claude-opus-4-6", name: "Claude Opus 4.6", provider: "Anthropic", requiredPlan: "pro", requiredPlanName: "Про", inputRub: 380, cacheReadRub: 19, outputRub: 1900, defaultInputRub: 380, defaultCacheReadRub: 19, defaultOutputRub: 1900, isCustom: false },
                { modelId: "anthropic/claude-sonnet-4.6", name: "Claude Sonnet 4.6", provider: "Anthropic", requiredPlan: "start", requiredPlanName: "Старт", inputRub: 280, cacheReadRub: 28, outputRub: 1400, defaultInputRub: 280, defaultCacheReadRub: 28, defaultOutputRub: 1400, isCustom: true }
              ]
            });
          }
          return j({ ok: true, items: [], users: [], requests: [], verifications: [], applications: [], payouts: [], payments: [], refunds: [], threads: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/views/admin-ai.js"), "frontend/views/admin-ai.js");
      vmRun(readFileText("frontend/views/admin-notifications.js"), "frontend/views/admin-notifications.js");
      vmRun(readFileText("frontend/views/admin.js"), "frontend/views/admin.js");
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(20);
      clickAction(envAdmDyn, { a: "go", v: "admin-ai" });
      await flushMicrotasks(12);
      clickAction(envAdmDyn, { a: "adm-subtab", tab: "admin-ai", v: "models" });
      await flushMicrotasks(8);
      const admModelsHtml = envAdmDyn.elements.get("main").innerHTML;
      const toneSelStart = admModelsHtml.indexOf('id="adm-ai-model-tone-sel"');
      const toneSelHtml = toneSelStart >= 0 ? admModelsHtml.slice(toneSelStart, admModelsHtml.indexOf("</select>", toneSelStart)) : "";
      assert(
        admModelsHtml.includes("Каталог моделей") &&
        admModelsHtml.includes("Добавить модель ИИ") &&
        admModelsHtml.includes("Claude Opus 4.6") &&
        admModelsHtml.includes("2/3 кл.") &&
        toneSelHtml.includes('value="amber"') &&
        !toneSelHtml.includes('value="gold"') &&
        !toneSelHtml.includes('value="indigo"') &&
        admModelsHtml.includes('data-a="adm-ai-model-delete" data-id="claude-opus-4-6">Удалить</button>') &&
        admModelsHtml.includes('data-a="adm-ai-model-delete" data-id="gigachat3">Скрыть</button>'),
        "expected Admin AI Models subtab to render dynamic catalog table, key counts (2/3 кл.), valid backend tone options, Удалить/Скрыть buttons"
      );

      // Проверяем кнопки toggle и sync в каталоге моделей
      clickAction(envAdmDyn, { a: "adm-ai-model-toggle", id: "claude-opus-4-6", enabled: "0" });
      await flushMicrotasks(6);
      assert(
        toggleCalls.length === 1 &&
        toggleCalls[0].modelId === "claude-opus-4-6" &&
        toggleCalls[0].enabled === false,
        "expected adm-ai-model-toggle to send flat { modelId, enabled } payload: got " + JSON.stringify(toggleCalls)
      );
      clickAction(envAdmDyn, { a: "adm-ai-models-sync" });
      await flushMicrotasks(6);
      assert(
        syncCalls.length === 1 && syncCalls[0].disableMissing === false,
        "expected adm-ai-models-sync to send disableMissing: false: got " + JSON.stringify(syncCalls)
      );
      globalThis.EGE.views.admin.handleChange({ value: "start", dataset: { admChange: "ai-model-plan", id: "claude-opus-4-6" } });
      await flushMicrotasks(6);
      assert(
        upsertCalls.some((c) => c.modelId === "claude-opus-4-6" && c.requiredPlan === "start") &&
        envAdmDyn.elements.get("toast").textContent.includes("Тариф модели"),
        "expected inline ai-model-plan select change to update model and show toast"
      );

      // Проверяем живой поиск в каталоге админки (не стирает фокус, обновляет #adm-ai-models-tbody)
      const admTbody = { innerHTML: "" };
      envAdmDyn.elements.set("adm-ai-models-tbody", admTbody);
      globalThis.EGE.views.admin.handleInput({ value: "opus 4.6", dataset: { admInput: "ai-models-search" } });
      assert(
        admTbody.innerHTML.includes("Claude Opus 4.6") &&
        !admTbody.innerHTML.includes("gigachat3"),
        "expected Admin Models live search to filter #adm-ai-models-tbody in place"
      );

      // Проверяем сохранение прайса модели со слэшем (не экранирует '/' в %2F и не ломается на регистре)
      clickAction(envAdmDyn, { a: "adm-subtab", tab: "admin-ai", v: "limits" });
      await flushMicrotasks(6);
      clickAction(envAdmDyn, { a: "adm-ai-model-price-save", id: "Anthropic/Claude-Sonnet-4.6" });
      await flushMicrotasks(6);
      assert(
        pricePostUrls.includes("/api/admin/model-prices/anthropic/claude-sonnet-4.6"),
        "expected model price save for slashed/mixed-case modelId to hit unescaped path: got " + JSON.stringify(pricePostUrls)
      );
      const admLimitsDynHtml = envAdmDyn.elements.get("main").innerHTML;
      assert(
        admLimitsDynHtml.includes("Ориентир: Claude Opus 4.6") &&
        !admLimitsDynHtml.includes("Claude Opus 5.5") &&
        !admLimitsDynHtml.includes("Opus 5.5"),
        "expected Admin Limits subtab to adapt benchmark formula cleanly when claude-opus-5-5 is absent"
      );
    }

    // БЛОК 47b: Админ-панель — перезагрузка глубоких хэшей, корректный маппинг заявок/споров/НПД/бэкапов/ЮKassa и фильтр заявок
    {
      const fetchedAdmUrls = [];
      const envAdmDeep = installGlobals({
        host: { backend: true, site: "admin" },
        hash: "#admin-ai",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          const u = String(url || "");
          fetchedAdmUrls.push(u);
          if (u === "/api/me") {
            return j({
              user: { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin", authProvider: "telegram" },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (u === "/api/docs") return j({ docs: {} });
          if (u === "/api/admin/auth/status") {
            return j({ ok: true, authenticated: true, authMode: "admin_session", phone: "+79990001122", user: { id: 1, username: "adm", displayName: "Алексей Админ", role: "admin" } });
          }
          if (u === "/api/admin/overview") return j({ ok: true, kpi: {}, finance: {}, system: {} });
          if (u.startsWith("/api/admin/ai-analytics")) {
            return j({
              ok: true,
              window: "24h",
              modelFilter: "all",
              usdRubRate: 95,
              summary: { totalCalls: 1, successCalls: 1, errorCalls: 0, rateLimitedCalls: 0, successRatePct: 100, totalCostUsd: 0.01, totalCostRub: 1, totalTokens: 100, inputTokens: 80, outputTokens: 20 },
              dailyBurn: { avgDailyCostUsd: 0.01, avgDailyCostRub: 1, ewmaDailyCostUsd: 0.01, ewmaDailyCostRub: 1, projectedMonthlyUsd: 0.3, projectedMonthlyRub: 30, todayCostUsd: 0.01, todayCostRub: 1, cacheSavedUsd: 0, cacheSavedRub: 0, spanDays: 1 },
              smartKeyCapacity: { totalKeys: 1, availableKeys: 1, availabilityPct: 100, effectiveAvailableKeys: 1, effectiveAvailabilityPct: 100, byModel: [], slots: [], unusedKeys: [] },
              gateway: { enabled: true, newApiOk: true, telemetry: {} },
              performanceByModel: [],
              timeSeries: { buckets: [], models: [] },
              userAnalytics: [],
              availableModels: [],
              modelCatalog: [],
              planLimits: [],
              modelPrices: []
            });
          }
          if (u.startsWith("/api/admin/disputes")) {
            return j({ ok: true, disputes: [{ id: "dsp-1", bookingId: "req-1", studentName: "Олег", tutorId: "t1", tutorName: "Иван Петров", reason: "first_lesson_guarantee", comment: "Преподаватель опоздал", amountRub: 2400, status: "open", createdAt: "2026-12-02T10:00:00Z" }] });
          }
          if (u.startsWith("/api/admin/requests")) {
            return j({ ok: true, requests: [{ id: "req-1", studentName: "Олег", tutorId: "t1", tutorName: "Иван Петров", subject: "Математика", slotDate: "2026-12-08", hourSlot: "17:00", finalPriceRub: 2400, status: "accepted", escrowStatus: "held" }] });
          }
          if (u.startsWith("/api/admin/npd-receipts")) {
            return j({ ok: true, receipts: [{ id: "1", payoutId: "pay-1", tutorId: "t1", tutorName: "Иван Петров", tutorInn: "770011223344", status: "registered", receiptUuid: "rcpt-42", receiptUrl: "https://lknpd.nalog.ru/rcpt-42", amountRub: 1800, errorMessage: "", createdAt: "2026-12-02T12:00:00Z" }] });
          }
          if (u === "/api/admin/ops") {
            return j({
              ok: true,
              payments: { provider: "yookassa", yookassaConfigured: true, tbankConfigured: false, pallyConfigured: false },
              monitoring: { total5xx: 0, alertsSent: 0, sentryEnabled: false },
              security: { rateLimiterStore: "postgres", otpStore: "postgres" },
              otpDelivery: { telegramGatewayConfigured: false },
              backups: {
                enabled: true,
                backupEngine: "rustic",
                lastBackupAt: "2026-12-03T01:00:00Z",
                filesCount: 2,
                recentFiles: [{ file: "bkp-1.tar.zst", sizeBytes: 4096, createdAt: "2026-12-03T01:00:00Z" }]
              }
            });
          }
          if (u === "/api/admin/scheduler") {
            return j({ ok: true, enabled: true, running: true, ticksTotal: 5, intervalSec: 60 });
          }
          if (u === "/api/admin/backups/snapshots") {
            return j({ ok: true, snapshots: [] });
          }
          return j({ ok: true, items: [], users: [], verifications: [], applications: [], payouts: [], payments: [], refunds: [], threads: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/views/admin-ai.js"), "frontend/views/admin-ai.js");
      vmRun(readFileText("frontend/views/admin-notifications.js"), "frontend/views/admin-notifications.js");
      vmRun(readFileText("frontend/views/admin.js"), "frontend/views/admin.js");
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(20);
      assert(
        fetchedAdmUrls.some((u) => u.startsWith("/api/admin/ai-analytics")) &&
        envAdmDeep.elements.get("main").innerHTML.includes("Аналитика ИИ и API-ключи"),
        "expected reloading /admin#admin-ai to automatically fetch /api/admin/ai-analytics without clicking Обновить"
      );

      clickAction(envAdmDeep, { a: "go", v: "admin-disputes" });
      await flushMicrotasks(8);
      assert(
        envAdmDeep.elements.get("main").innerHTML.includes("Преподаватель опоздал"),
        "expected admin disputes card to render d.comment"
      );
      clickAction(envAdmDeep, { a: "adm-subtab", tab: "admin-disputes", v: "requests" });
      await flushMicrotasks(8);
      const admReqHtml = envAdmDeep.elements.get("main").innerHTML;
      assert(
        admReqHtml.includes("2026-12-08 17:00") && /2[\s\u00a0\u202f]?400/.test(admReqHtml),
        "expected admin requests journal to render slotDate, hourSlot, and finalPriceRub"
      );

      clickAction(envAdmDeep, { a: "go", v: "admin-finance" });
      await flushMicrotasks(6);
      clickAction(envAdmDeep, { a: "adm-subtab", tab: "admin-finance", v: "npd" });
      await flushMicrotasks(8);
      const admNpdHtml = envAdmDeep.elements.get("main").innerHTML;
      assert(
        admNpdHtml.includes("registered") &&
        admNpdHtml.includes("rcpt-42") &&
        admNpdHtml.includes("https://lknpd.nalog.ru/rcpt-42"),
        "expected admin npd subtab to render backend status, receiptUuid, and receiptUrl fields"
      );

      clickAction(envAdmDeep, { a: "go", v: "admin-system" });
      await flushMicrotasks(8);
      assert(
        envAdmDeep.elements.get("main").innerHTML.includes("ЮKassa") &&
        envAdmDeep.elements.get("main").innerHTML.includes("Настроена"),
        "expected admin system ops card to recognize yookassaConfigured=true"
      );
      clickAction(envAdmDeep, { a: "adm-subtab", tab: "admin-system", v: "scheduler" });
      await flushMicrotasks(8);
      const admSchedHtml = envAdmDeep.elements.get("main").innerHTML;
      assert(
        admSchedHtml.includes("2026-12-03 01:00") && admSchedHtml.includes("bkp-1.tar.zst"),
        "expected admin scheduler subtab to render lastBackupAt and recentFiles fallback"
      );

      clickAction(envAdmDeep, { a: "go", v: "admin-users" });
      await flushMicrotasks(8);
      clickAction(envAdmDeep, { a: "adm-subtab", tab: "admin-users", v: "applications" });
      await flushMicrotasks(8);
      clickAction(envAdmDeep, { a: "adm-filter", key: "appStatus", v: "approved" });
      await flushMicrotasks(8);
      assert(
        fetchedAdmUrls.some((u) => u.includes("/api/admin/tutor-applications") && u.includes("status=approved")),
        "expected changing appStatus filter to re-fetch /api/admin/tutor-applications?status=approved"
      );
    }

    // БЛОК 48: Плавное затухание верхнего/нижнего краёв ленты чата, плавающая верхняя панель и кнопка прокрутки вниз (#ta-scroll-down-btn)
    {
      const taCssText = readFileText("frontend/styles/teacher-agent.css");
      const taRailCssText = readFileText("frontend/styles/teacher-agent-rail.css");
      assert(
        taCssText.includes(".ta-chat-log.has-top-fade") &&
        taCssText.includes(".ta-chat-log.has-bottom-fade") &&
        taCssText.includes(".ta-chat-log.has-top-fade.has-bottom-fade") &&
        taCssText.includes("mask-image:") &&
        taCssText.includes(".ta-scroll-down-btn") &&
        taCssText.includes(".ta-scroll-down-btn.is-visible") &&
        taCssText.includes(".ta-scroll-down-btn.is-tap-pulse") &&
        taCssText.includes("margin-inline: auto;") &&
        !taCssText.includes("translate(-50%") &&
        taCssText.includes(':root[data-theme="dark"] .ta-scroll-down-btn') &&
        /\.ta-workspace-body\.is-unified-side\s+\.ta-open-chat\s*>\s*\.ta-session-bar\s*\{[^}]*position:\s*absolute;[^}]*pointer-events:\s*none;/.test(taRailCssText) &&
        /#ta-workspace\s+\.ta-workspace-body\.is-unified-side\s+\.ta-chat-log\s*\{[^}]*padding-top:\s*64px;/.test(taRailCssText),
        "expected teacher-agent.css and teacher-agent-rail.css to define smooth top/bottom fade masks, floating desktop session bar, and centered circular scroll-down button"
      );
      const envScrollUi = installGlobals({
        host: { backend: true },
        hash: "#teacher-agent",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: { id: 902, username: "scroll_tutor", displayName: "Скролл", role: "tutor", roles: ["tutor"] },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (url === "/api/teacher-agent/state") {
            return j({
              ok: true,
              config: { defaultModelId: "gigachat3", availableModels: [{ id: "gigachat3", name: "GigaChat 3", locked: false }] },
              chatSessions: [],
              workSessions: [],
              workProjects: []
            });
          }
          return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      const wsHtml = envScrollUi.elements.get("main").innerHTML;
      assert(
        wsHtml.includes('id="ta-scroll-down-btn"') &&
        wsHtml.includes('data-a="ta-scroll-bottom"'),
        "expected composer wrap to render #ta-scroll-down-btn with ta-scroll-bottom action"
      );

      const mkClassList = () => {
        const set = new Set();
        return {
          add: (c) => set.add(c),
          remove: (c) => set.delete(c),
          contains: (c) => set.has(c),
          toggle: (c, force) => {
            if (force === true) { set.add(c); return true; }
            if (force === false) { set.delete(c); return false; }
            if (set.has(c)) { set.delete(c); return false; }
            set.add(c);
            return true;
          }
        };
      };
      const mockLog = { scrollHeight: 1200, clientHeight: 400, scrollTop: 200, classList: mkClassList() };
      const mockBtn = { attrs: {}, tabIndex: -1, classList: mkClassList(), setAttribute(k, v) { this.attrs[k] = String(v); } };
      envScrollUi.elements.set("ta-chat-log", mockLog);
      envScrollUi.elements.set("ta-scroll-down-btn", mockBtn);

      globalThis.EGE._ta.syncChatScrollUi(mockLog);
      assert(
        mockLog.classList.contains("has-top-fade") &&
        mockLog.classList.contains("has-bottom-fade") &&
        mockBtn.classList.contains("is-visible") &&
        mockBtn.attrs["aria-hidden"] === "false" &&
        mockBtn.tabIndex === 0,
        "expected syncChatScrollUi to enable top and bottom fades and show scroll-down button in middle of scroll"
      );

      clickAction(envScrollUi, { a: "ta-scroll-bottom" });
      await flushMicrotasks(2);
      assert(
        mockLog.scrollTop === 1200 &&
        mockLog.classList.contains("has-top-fade") &&
        !mockLog.classList.contains("has-bottom-fade") &&
        !mockBtn.classList.contains("is-visible") &&
        mockBtn.attrs["aria-hidden"] === "true" &&
        mockBtn.tabIndex === -1,
        "expected clicking ta-scroll-bottom to scroll to bottom, keep top fade, and clear bottom fade/button"
      );

      mockLog.scrollTop = 0;
      globalThis.EGE._ta.syncChatScrollUi(mockLog);
      assert(
        !mockLog.classList.contains("has-top-fade") &&
        mockLog.classList.contains("has-bottom-fade") &&
        mockBtn.classList.contains("is-visible"),
        "expected syncChatScrollUi at top of log to clear top fade while keeping bottom fade"
      );
    }

    // БЛОК 49: Привязка Google и GitHub в профилях преподавателя и ученика (OAuth next, fallback и Enter/Escape)
    {
      const tutorOAuthEnv = installGlobals({
        host: { backend: true, demoMode: false, site: "tutor" },
        pathname: "/tutor",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: {
                id: 701,
                username: "tut_oauth",
                displayName: "Елена Орлова",
                authProvider: "phone",
                role: "tutor",
                roles: ["tutor"],
                linkedProviders: {
                  local: { connected: false },
                  phone: { connected: true },
                  google: { connected: false, email: "" },
                  github: { connected: false, email: "", username: "" },
                  telegram: { connected: false, username: "", botLinked: false }
                }
              },
              providers: { local: true, phone: true, google: true, github: true, telegram: true }
            });
          }
          if (url === "/api/docs") {
            return j({ docs: { profile: { name: "Елена Орлова", role: "tutor", workspaceMode: "tutor", contactVerified: true, phone: "+79142100571" } } });
          }
          if (url.startsWith("/api/tutor/summary")) return j({ ok: true, profiles: [] });
          if (url.startsWith("/api/tutor/profiles")) return j({ ok: true, profiles: [] });
          if (url.startsWith("/api/bookings")) return j({ ok: true, bookings: [] });
          if (url.startsWith("/api/leads")) return j({ ok: true, leads: [] });
          if (url.startsWith("/api/tutors")) return j({ ok: true, tutors: [] });
          if (url.startsWith("/api/market/state")) return j({ ok: true, wallet: { balanceRub: 0 }, bookings: [], notifications: [] });
          if (url.startsWith("/api/chats")) return j({ ok: true, chats: [], unreadTotal: 0 });
          if (url === "/api/telegram/status") return j({ ok: true, linked: false, binding: null });
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      clickAction(tutorOAuthEnv, { a: "go", v: "tutor-profile" });
      await flushMicrotasks(4);
      const oauthProfHtml = tutorOAuthEnv.elements.get("main").innerHTML;
      assert(
        oauthProfHtml.includes('href="/api/auth/google/start?mode=link&role=tutor&next=%2Ftutor%23tutor-profile"') &&
        oauthProfHtml.includes('href="/api/auth/github/start?mode=link&scope=repo&role=tutor&next=%2Ftutor%23tutor-profile"'),
        "expected tutor profile OAuth links to return to #tutor-profile"
      );

      let tutorAccountPutCount = 0;
      const docPatched = [];
      const tutorManualEnv = installGlobals({
        host: { backend: true, demoMode: false, site: "tutor" },
        pathname: "/tutor",
        fetch: async (url, init) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: {
                id: 702,
                username: "tut_local",
                displayName: "Елена Орлова",
                authProvider: "phone",
                role: "tutor",
                roles: ["tutor"],
                linkedProviders: {
                  local: { connected: false },
                  phone: { connected: true },
                  google: { connected: false, email: "" },
                  github: { connected: false, email: "", username: "" },
                  telegram: { connected: false, username: "", botLinked: false }
                }
              },
              providers: { local: false, phone: true, google: false, github: false, telegram: true }
            });
          }
          if (url === "/api/docs") {
            return j({
              docs: {
                profile: {
                  name: "Елена Орлова",
                  role: "tutor",
                  workspaceMode: "tutor",
                  contactVerified: true,
                  phone: "+79142100572",
                  linkedGoogle: { connected: true, email: "from.doc@gmail.com" }
                }
              }
            });
          }
          if (url.startsWith("/api/docs/profile")) {
            docPatched.push(JSON.parse((init && init.body) || "{}"));
            return j({ ok: true });
          }
          if (url === "/api/tutor/account") {
            tutorAccountPutCount += 1;
            return j({ ok: true, account: { name: "Елена Орлова" }, profiles: [] });
          }
          if (url.startsWith("/api/tutor/summary")) return j({ ok: true, profiles: [] });
          if (url.startsWith("/api/tutor/profiles")) return j({ ok: true, profiles: [] });
          if (url.startsWith("/api/bookings")) return j({ ok: true, bookings: [] });
          if (url.startsWith("/api/leads")) return j({ ok: true, leads: [] });
          if (url.startsWith("/api/tutors")) return j({ ok: true, tutors: [] });
          if (url.startsWith("/api/market/state")) return j({ ok: true, wallet: { balanceRub: 0 }, bookings: [], notifications: [] });
          if (url.startsWith("/api/chats")) return j({ ok: true, chats: [], unreadTotal: 0 });
          if (url === "/api/telegram/status") return j({ ok: true, linked: false, binding: null });
          return j({ ok: true });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(12);
      clickAction(tutorManualEnv, { a: "go", v: "tutor-profile" });
      await flushMicrotasks(4);
      const hydratedTutorHtml = tutorManualEnv.elements.get("main").innerHTML;
      assert(
        hydratedTutorHtml.includes("from.doc@gmail.com") &&
        hydratedTutorHtml.includes('data-a="tc-messenger-unlink" data-ch="google"'),
        "expected tutor profile to render manual linkedGoogle hydrated from docs.profile"
      );

      clickAction(tutorManualEnv, { a: "tc-messenger-unlink", ch: "google" });
      await flushMicrotasks(3);
      assert(
        !tutorManualEnv.elements.get("main").innerHTML.includes("from.doc@gmail.com") &&
        tutorAccountPutCount === 0,
        "expected unlinking manual Google to clear badge without calling /api/tutor/account"
      );

      clickAction(tutorManualEnv, { a: "tc-messenger-open", ch: "google" });
      await flushMicrotasks(2);
      const inlineGoogleHtml = tutorManualEnv.elements.get("main").innerHTML;
      assert(
        inlineGoogleHtml.includes('id="tc-hh-google"') &&
        inlineGoogleHtml.includes("Google OAuth не настроен на этом сервере"),
        "expected tutor inline Google form to show local server OAuth hint"
      );

      tutorManualEnv.emitDoc("input", { target: { id: "tc-hh-google", value: "new.tutor@gmail.com", dataset: { tc: "google" } } });
      tutorManualEnv.emitDoc("keydown", { target: { id: "tc-hh-google" }, key: "Enter", preventDefault() {} });
      await flushMicrotasks(3);
      const relinkedTutorHtml = tutorManualEnv.elements.get("main").innerHTML;
      assert(
        relinkedTutorHtml.includes("new.tutor@gmail.com") &&
        relinkedTutorHtml.includes("Привязан ✓") &&
        tutorAccountPutCount === 0,
        "expected Enter in #tc-hh-google to link manual Google email cleanly"
      );

      clickAction(tutorManualEnv, { a: "go", v: "profile" });
      await flushMicrotasks(3);
      clickAction(tutorManualEnv, { a: "pf-link-github" });
      await flushMicrotasks(2);
      assert(
        tutorManualEnv.elements.get("main").innerHTML.includes('id="pf-link-github-inp"') &&
        tutorManualEnv.elements.get("main").innerHTML.includes("GitHub OAuth не настроен на этом сервере"),
        "expected student profile GitHub inline box to show OAuth hint"
      );
      tutorManualEnv.emitDoc("input", { target: { id: "pf-link-github-inp", value: "https://github.com/octocat-tutor", dataset: { d: "pf.linkGithub" } } });
      tutorManualEnv.emitDoc("keydown", { target: { id: "pf-link-github-inp" }, key: "Enter", preventDefault() {} });
      await flushMicrotasks(3);
      const stuGithubHtml = tutorManualEnv.elements.get("main").innerHTML;
      assert(
        stuGithubHtml.includes("@octocat-tutor") &&
        stuGithubHtml.includes("Привязан ✓") &&
        EGE._tutorCab.tState().account.github === "octocat-tutor",
        "expected Enter in #pf-link-github-inp to link GitHub and mirror to tutor account"
      );
    }

    // БЛОК 50: UX/UI-регрессии (z-index оверлеев, ось X графиков ИИ, dark mode превью, voice-mirror + iOS 16px, Escape/Enter, токены и классы)
    {
      const baseCss = readFileText("ux-ui/styles/base.css");
      const mktCssFront = readFileText("frontend/styles/marketplace.css");
      const mktCssUx = readFileText("ux-ui/styles/marketplace.css");
      const taCss = readFileText("frontend/styles/teacher-agent.css");
      const taCardsCss = readFileText("frontend/styles/teacher-agent-cards.css");
      const admCss = readFileText("frontend/styles/admin.css");
      const cbJs = readFileText("frontend/views/course-builder.js");

      assert(
        /\.toast\s*\{[^}]*z-index:\s*1400\b/.test(baseCss) &&
        /\.modal-back\s*\{[^}]*z-index:\s*200\b/.test(baseCss) &&
        baseCss.includes(".auth-err {") &&
        /@media\s*\(max-width:\s*899px\)\s*\{\s*\.modal-card textarea\s*\{\s*font-size:\s*16px;\s*\}/.test(baseCss),
        "expected base.css to elevate .toast (1400) & .modal-back (200), style .auth-err, and set 16px mobile textarea"
      );

      for (const [cssName, cssSrc] of [["frontend/styles/marketplace.css", mktCssFront], ["ux-ui/styles/marketplace.css", mktCssUx]]) {
        assert(
          !cssSrc.includes("var(--ink2)") &&
          cssSrc.includes(".mkt-subj-empty {") &&
          /\.tc-gcal-shell\.is-mode-week\s*\{[^}]*isolation:\s*isolate;/.test(cssSrc) &&
          cssSrc.includes(".mc-input,") &&
          cssSrc.includes(".mc-search-inp,") &&
          cssSrc.includes("font-size: 16px;"),
          `expected ${cssName} to fix --ink2 -> --ink-2, style .mkt-subj-empty, isolate gcal shell, and enforce 16px mobile inputs`
        );
      }

      const mirrorBlockMatch = /\.ta-input-mirror\s*\{([^}]+)\}/.exec(taCss);
      assert(
        mirrorBlockMatch &&
        mirrorBlockMatch[1].includes("padding: 2px 4px 2px;") &&
        mirrorBlockMatch[1].includes("font-size: 15px;") &&
        mirrorBlockMatch[1].includes("line-height: 1.46;") &&
        /#ta-workspace \.ta-ag-input,\s*#ta-workspace \.ta-input-mirror\s*\{\s*font-size:\s*16px;\s*\}/.test(taCss),
        "expected teacher-agent.css .ta-input-mirror to match .ta-ag-input and enforce 16px on mobile"
      );

      assert(
        taCardsCss.includes(':root[data-theme="dark"] .ta-doc-toggle-btn.is-zoom') &&
        taCardsCss.includes(':root[data-theme="dark"] .ta-doc-zoom-fit-btn.is-active'),
        "expected teacher-agent-cards.css to keep dark-mode specificity for .is-zoom and .is-active"
      );

      assert(
        admCss.includes(".adm-status {") &&
        admCss.includes(".adm-status.is-ok") &&
        admCss.includes(".adm-status.is-warn"),
        "expected admin.css to style .adm-status gateway banner pills"
      );

      assert(
        !cbJs.includes("cb-mat-upload-progress") &&
        !cbJs.includes('mkt-subj-group"') &&
        !cbJs.includes("mkt-subj-group-title"),
        "expected course-builder.js to use canonical .cb-mat-upload-prog and .mkt-subj-cat classes"
      );

      const hours = ["16:00", "17:00", "18:00", "19:00", "20:00", "21:00", "22:00", "23:00", "00:00", "01:00", "02:00", "03:00", "04:00", "05:00", "06:00", "07:00", "08:00", "09:00", "10:00", "11:00", "12:00", "13:00"];
      const buckets24 = [{ label: "12-01 15:00", totalCalls: 0, totalCostRub: 0, totalCostUsd: 0, totalTokens: 0, byModel: {} }]
        .concat(hours.map((lbl, idx) => ({
          label: lbl,
          totalCalls: idx === 10 ? 1 : 0,
          totalCostRub: idx === 10 ? 15 : 0,
          totalCostUsd: idx === 10 ? 0.16 : 0,
          totalTokens: idx === 10 ? 1200 : 0,
          byModel: idx === 10 ? { "claude-fable-5-2": { calls: 1, costRub: 15, costUsd: 0.16, tokens: 1200 } } : {}
        })))
        .concat([{ label: "12-02 14:00", totalCalls: 0, totalCostRub: 0, totalCostUsd: 0, totalTokens: 0, byModel: {} }]);

      const envUxAdm = installGlobals({
        host: { backend: true, site: "admin" },
        hash: "#admin-ai",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          const u = String(url || "");
          if (u === "/api/me") return j({ user: { id: 1, username: "adm", displayName: "Админ", role: "admin" }, providers: { local: true } });
          if (u === "/api/docs") return j({ docs: {} });
          if (u === "/api/admin/auth/status") return j({ ok: true, authenticated: true, user: { id: 1, role: "admin" } });
          if (u.startsWith("/api/admin/ai-analytics")) {
            return j({
              ok: true,
              window: "24h",
              modelFilter: "all",
              usdRubRate: 95,
              summary: { totalCalls: 1, successCalls: 1, errorCalls: 0, rateLimitedCalls: 0, successRatePct: 100, totalCostUsd: 0.16, totalCostRub: 15, totalTokens: 1200, inputTokens: 800, cacheReadTokens: 0, cacheWriteTokens: 0, outputTokens: 400, cacheHitPct: 0, avgRpm: 0, peakRpm: 1, avgTpm: 50, avgTokensPerCall: 1200 },
              dailyBurn: { avgDailyCostUsd: 0.16, avgDailyCostRub: 15, ewmaDailyCostUsd: 0.16, ewmaDailyCostRub: 15, projectedMonthlyUsd: 4.8, projectedMonthlyRub: 450, todayCostUsd: 0.16, todayCostRub: 15, cacheSavedUsd: 0, cacheSavedRub: 0, spanDays: 1, byDay: [] },
              smartKeyCapacity: { totalKeys: 1, availableKeys: 1, availabilityPct: 100, effectiveAvailableKeys: 1, effectiveAvailabilityPct: 100, byModel: [], slots: [], unusedKeys: [] },
              gateway: { enabled: true, newApiOk: true, telemetry: {} },
              performanceByModel: [{ model: "claude-fable-5-2", calls: 1, costRub: 15, costUsd: 0.16, tokens: 1200 }],
              timeSeries: { buckets: buckets24, models: [{ id: "claude-fable-5-2", color: "#16a34a" }] },
              userAnalytics: [],
              availableModels: ["claude-fable-5-2"],
              modelCatalog: [],
              planLimits: [],
              modelPrices: []
            });
          }
          return j({ ok: true, items: [], users: [], requests: [], verifications: [], applications: [], payouts: [], payments: [], refunds: [], threads: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/views/admin-ai.js"), "frontend/views/admin-ai.js");
      vmRun(readFileText("frontend/views/admin-notifications.js"), "frontend/views/admin-notifications.js");
      vmRun(readFileText("frontend/views/admin.js"), "frontend/views/admin.js");
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(20);

      const picked24 = globalThis.EGE._adminAi.pickNonOverlappingXTicks(buckets24, (i) => 56 + (i + 0.5) * (688 / 24), 8, 8);
      assert(
        picked24[0] === 0 &&
        picked24[picked24.length - 1] === 23 &&
        !picked24.includes(20),
        `expected pickNonOverlappingXTicks to drop colliding 11:00 tick (idx 20), got ${JSON.stringify(picked24)}`
      );

      const admSvgHtml = envUxAdm.elements.get("main").innerHTML;
      const chartSvgStart = admSvgHtml.indexOf('<svg class="adm-ai-svg"');
      const firstSvgEnd = chartSvgStart >= 0 ? admSvgHtml.indexOf("</svg>", chartSvgStart) : -1;
      const firstSvg = (chartSvgStart >= 0 && firstSvgEnd > chartSvgStart) ? admSvgHtml.slice(chartSvgStart, firstSvgEnd) : "";
      const xAxisSpans = [];
      const xTxtRe = /<text class="adm-ai-axis-txt[^"]*" x="([^"]+)" y="225" text-anchor="([^"]+)">([^<]+)<\/text>/g;
      let xm;
      while ((xm = xTxtRe.exec(firstSvg)) !== null) {
        const x = Number(xm[1]);
        const anc = xm[2];
        const lbl = xm[3];
        const w = Math.max(24, lbl.length * 6.9);
        const left = anc === "start" ? x : (anc === "end" ? x - w : x - w / 2);
        const right = anc === "start" ? x + w : (anc === "end" ? x : x + w / 2);
        xAxisSpans.push({ lbl, left, right });
      }
      assert(xAxisSpans.length >= 4 && xAxisSpans[0].lbl === "12-01 15:00" && xAxisSpans[xAxisSpans.length - 1].lbl === "12-02 14:00", "expected first and last X-axis labels preserved in SVG");
      for (let i = 1; i < xAxisSpans.length; i += 1) {
        assert(
          xAxisSpans[i].left > xAxisSpans[i - 1].right,
          `expected non-overlapping SVG X-axis labels, but '${xAxisSpans[i - 1].lbl}' (${xAxisSpans[i - 1].right.toFixed(1)}) overlapped '${xAxisSpans[i].lbl}' (${xAxisSpans[i].left.toFixed(1)})`
        );
      }

      globalThis.EGE.views.admin._state.modal = { kind: "user-delete", id: "u-x", name: "Тест" };
      envUxAdm.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(globalThis.EGE.views.admin._state.modal === null, "expected global Escape to dismiss admin modal");

      globalThis.EGE.views.admin._state.modal = { kind: "user-delete", id: "u-x", name: "Тест" };
      const grabberTarget = {
        tagName: "DIV",
        isContentEditable: false,
        dataset: { a: "adm-modal-close" },
        getAttribute: (k) => (k === "role" ? "button" : null),
        closest: (sel) => (sel === '[role="button"][data-a]' ? grabberTarget : null)
      };
      envUxAdm.emitDoc("keydown", { key: "Enter", target: grabberTarget, preventDefault() {} });
      await flushMicrotasks(2);
      assert(globalThis.EGE.views.admin._state.modal === null, "expected Enter on [role='button'][data-a] to activate adm-modal-close");

      const envUxTa = installGlobals({
        host: { backend: true },
        hash: "#teacher-agent",
        fetch: async (url) => {
          const j = (obj) => ({ ok: true, status: 200, headers: { get: () => "application/json" }, json: async () => obj });
          if (url === "/api/me") {
            return j({
              user: { id: 909, username: "ux_ta", displayName: "Тьютор", role: "tutor", roles: ["tutor"] },
              ai: { enabled: true, provider: "mock" },
              providers: { local: true }
            });
          }
          if (url === "/api/teacher-agent/state") {
            return j({
              ok: true,
              config: {
                defaultModelId: "claude-sonnet-4-6",
                availableModels: [
                  { id: "claude-sonnet-4-6", name: "Claude Sonnet 4.6", locked: false, hasThinking: true, thinkingLevels: ["Low", "Medium", "High"], defaultEffort: "Medium" }
                ]
              },
              chatSessions: [],
              workSessions: [],
              workProjects: []
            });
          }
          if (String(url).startsWith("/api/teacher-agent/resources")) return j({ ok: true, items: [], categories: [] });
          if (String(url).startsWith("/api/teacher-agent/automations")) return j({ ok: true, schedules: [], jobs: [], summary: {} });
          return j({ ok: true, bookings: [], leads: [], profiles: [], threads: [], notifications: [] });
        }
      });
      loadScripts(dataScripts);
      vmRun(readFileText("frontend/app.js"), "frontend/app.js");
      await flushMicrotasks(15);

      const uxTaState = globalThis.EGE.views.teacherAgent._state;
      clickAction(envUxTa, { a: "ta-main-mode", mode: "work" });
      await flushMicrotasks(2);
      clickAction(envUxTa, { a: "ta-res-open" });
      await flushMicrotasks(6);
      assert(uxTaState.resModalOpen === true, "expected ta-res-open to open MCP resources modal in Работа mode");
      envUxTa.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(uxTaState.resModalOpen === false, "expected Escape to close MCP resources modal");

      clickAction(envUxTa, { a: "ta-auto-open" });
      await flushMicrotasks(6);
      assert(uxTaState.autoModalOpen === true, "expected ta-auto-open to open automations modal in Работа mode");
      envUxTa.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(uxTaState.autoModalOpen === false, "expected Escape to close automations modal");
      clickAction(envUxTa, { a: "ta-main-mode", mode: "chat" });
      await flushMicrotasks(2);

      clickAction(envUxTa, { a: "tutor-contact-open", tutorId: "t-1", tutorName: "Репетитор", ch: "tg" });
      await flushMicrotasks(2);
      assert(envUxTa.elements.get("modal-root").innerHTML.includes("Репетитор"), "expected tutor-contact-open to render tutor contact modal");
      envUxTa.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(!envUxTa.elements.get("modal-root").innerHTML.trim(), "expected global Escape to dismiss tutorContactModal");

      clickAction(envUxTa, { a: "ta-model-effort-open", model: "claude-sonnet-4-6" });
      await flushMicrotasks(2);
      assert(uxTaState.modelMenuOpen === true && uxTaState.effortFlyoutModelId === "claude-sonnet-4-6", "expected effort flyout open inside model menu");
      envUxTa.emitDoc("click", {
        target: { closest: (sel) => (sel === "#ta-model-popover" ? {} : null) },
        preventDefault() {}
      });
      await flushMicrotasks(2);
      assert(uxTaState.modelMenuOpen === true && uxTaState.effortFlyoutModelId === "", "expected tapping inside #ta-model-popover outside flyout to close only effort flyout");

      // Web-search sources render as safe external links (no javascript: URLs, no search toggle button)
      uxTaState.chatMessages.push({
        id: "msg-web-test",
        role: "assistant",
        content: "Вышло обновление Barotrauma 1.11.",
        sources: [
          {
            docId: "web:abc123",
            docTitle: "Barotrauma Patch",
            section: "store.steampowered.com",
            url: "https://store.steampowered.com/news/app/602960"
          },
          {
            docId: "bad-src",
            docTitle: "Unsafe Source",
            section: "bad",
            url: "javascript:alert(1)"
          }
        ]
      });
      globalThis.EGE._ta.renderApp();
      await flushMicrotasks(2);
      const taMainHtml = envUxTa.elements.get("main").innerHTML;
      assert(
        taMainHtml.includes('<a class="ta-pill ta-source-chip is-clickable is-web" href="https://store.steampowered.com/news/app/602960" target="_blank" rel="noopener noreferrer"'),
        "expected https web source to render as safe external link chip"
      );
      assert(
        !taMainHtml.includes("javascript:alert(1)"),
        "expected non-http(s) source url to be rejected from external anchor href"
      );

      // Pending PDF / DOCX cards render extraction status & summary badges inside .ta-ag-file-card
      uxTaState.pendingFiles = [
        {
          id: "att-pdf-1",
          name: "report.pdf",
          kind: "file",
          extracting: false,
          extracted: true,
          extractError: "",
          metaSummary: "PDF · 4 стр.",
          text: "Текст отчёта"
        },
        {
          id: "att-docx-2",
          name: "plan.docx",
          kind: "file",
          extracting: true,
          extracted: false,
          extractError: "",
          metaSummary: "",
          text: ""
        }
      ];
      globalThis.EGE._ta.renderApp();
      await flushMicrotasks(2);
      const taDocHtml = envUxTa.elements.get("main").innerHTML;
      assert(
        taDocHtml.includes("ta-ag-file-card") &&
        taDocHtml.includes("ta-ag-file-status") &&
        taDocHtml.includes("PDF · 4 стр.") &&
        taDocHtml.includes("Читаю…") &&
        taDocHtml.includes("is-loading"),
        "expected pending PDF and DOCX attachment cards to show extracted summary and loading status"
      );
      uxTaState.pendingFiles = [];
      const railSrc = readFileText("frontend/views/teacher-agent-rail.js");
      assert(
        railSrc.includes('id="ta-proj-files-inp"') &&
        railSrc.includes(".pdf,.docx,") &&
        railSrc.includes(".xlsx"),
        "expected project file picker #ta-proj-files-inp to accept PDF, DOCX, and XLSX documents"
      );

      // Проверка UI модалки «Память ИИ» (mem0ai · teacher-agent-memory.js)
      const idxHtmlMem = readFileText("frontend/index.html");
      assert(
        idxHtmlMem.includes("styles/teacher-agent-memory.css") &&
        idxHtmlMem.includes("views/teacher-agent-memory.js"),
        "expected teacher-agent-memory CSS and JS included in frontend/index.html"
      );
      const taMemApi = globalThis.EGE._ta;
      assert(
        typeof taMemApi.renderMemoryTriggerBtnHTML === "function" &&
        typeof taMemApi.renderMemoryModalHTML === "function" &&
        typeof taMemApi.registerMemoryActions === "function",
        "expected teacher-agent-memory helpers registered on EGE._ta"
      );
      uxTaState.memoryLoaded = true;
      uxTaState.memoryEnabled = true;
      uxTaState.memoryCustomInstructions = "Отвечай кратко и структурно.";
      uxTaState.memoryInstructionsDraft = "Отвечай кратко и структурно.";
      uxTaState.memoryItems = [
        { id: "m-1", memory: "Преподаёт физику в 11 классе", createdAt: "2026-12-03T10:00:00Z", updatedAt: "2026-12-03T10:00:00Z" }
      ];
      uxTaState.memoryCount = 1;
      uxTaState.memoryModalOpen = true;
      taMemApi.renderApp();
      await flushMicrotasks(2);
      const memOpenHtml = envUxTa.elements.get("main").innerHTML;
      assert(
        memOpenHtml.includes('id="ta-memory-toggle"') &&
        memOpenHtml.includes('id="ta-memory-modal"') &&
        memOpenHtml.includes("Память ИИ") &&
        memOpenHtml.includes('id="ta-mem-enabled-switch"') &&
        memOpenHtml.includes("Персональные инструкции") &&
        memOpenHtml.includes("Преподаёт физику в 11 классе"),
        "expected Memory modal and trigger button to render toggle, custom instructions, and saved mem0 facts"
      );
      envUxTa.emitDoc("keydown", { key: "Escape", preventDefault() {} });
      await flushMicrotasks(2);
      assert(uxTaState.memoryModalOpen === false, "expected Escape to close Memory modal");

      // Проверка рендера сгенерированного графика PNG (vl-convert render_chart) внутри ответа чата
      uxTaState.chatMessages.push({
        id: "msg-chart-test",
        role: "assistant",
        content: "Построил график динамики баллов.",
        uiBlocks: [
          {
            type: "generated_file",
            data: {
              id: "chart-abc12345",
              title: "Динамика баллов",
              filename: "dinamika_ballov.png",
              ext: "png",
              sizeBytes: 48200,
              downloadUrl: "/api/teacher-agent/files/chart-abc12345/download"
            }
          }
        ]
      });
      taMemApi.renderApp();
      await flushMicrotasks(2);
      const chartMsgHtml = envUxTa.elements.get("main").innerHTML;
      assert(
        chartMsgHtml.includes('class="ta-gen-media-link"') &&
        chartMsgHtml.includes('class="ta-gen-media-img"') &&
        chartMsgHtml.includes("/api/teacher-agent/files/chart-abc12345/download") &&
        chartMsgHtml.includes("inline=1"),
        "expected rendered PNG chart generated_file block to render clickable inline image link"
      );

      // Проверка скрытой админ-панели «Стенд Кейса №3» (teacher-agent-stand.js)
      assert(
        idxHtmlMem.includes("styles/teacher-agent-stand.css") &&
        idxHtmlMem.includes("views/teacher-agent-stand.js"),
        "expected teacher-agent-stand CSS and JS included in frontend/index.html"
      );
      assert(
        typeof taMemApi.renderAdminStandTriggerBtnHTML === "function" &&
        typeof taMemApi.renderAdminStandModalHTML === "function" &&
        typeof taMemApi.registerAdminStandActions === "function",
        "expected teacher-agent-stand helpers registered on EGE._ta"
      );
      uxTaState.data.adminStand = null;
      uxTaState.adminStandModalOpen = false;
      assert(
        taMemApi.renderAdminStandTriggerBtnHTML() === "",
        "expected Admin Stand trigger button to be hidden for non-admin users"
      );
      uxTaState.data.adminStand = {
        enabled: true,
        seeded: true,
        todayIso: "2026-12-04",
        lessonsTodayCount: 2,
        publicationsCount: 0,
        scheduleOutage: true,
        promptInjection: false,
        sampleSqlFilename: "student_join_prac4.sql"
      };
      uxTaState.adminStandModalOpen = true;
      taMemApi.renderApp();
      await flushMicrotasks(2);
      const standHtml = envUxTa.elements.get("main").innerHTML;
      assert(
        standHtml.includes('id="ta-admin-stand-toggle"') &&
        standHtml.includes('ta-admin-stand-alert-dot') &&
        standHtml.includes('id="ta-admin-stand-modal"') &&
        standHtml.includes("Стенд Кейса №3") &&
        standHtml.includes("Сбой источника расписания") &&
        standHtml.includes("student_join_prac4.sql"),
        "expected Admin Stand pill (with active alert dot) and modal controls for admin user"
      );
      uxTaState.adminStandModalOpen = false;
    }

    out("APP_SMOKE_TESTS_OK");
    if (isNode) process.exit(0);
    if (typeof quit === "function") quit(0);
  }

  main().catch((err) => {
    out(String(err) + (err && err.stack ? "\n" + err.stack : ""));
    if (isNode) process.exit(1);
    if (typeof quit === "function") quit(1);
    throw err;
  });
})();
