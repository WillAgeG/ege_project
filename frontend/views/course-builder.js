/* Студия курсов: иерархия модулей/тем/шагов, редактор шагов, предпросмотр «Глазами ученика» и обработчики. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const TA = (EGE._ta = EGE._ta || {});

  const {
    esc,
    ruPlur,
    COURSE_SUBJECT_CHIPS,
    COURSE_TONES,
    COURSE_PRESETS,
    SVFU_SDO_DEFAULT_PATHS,
    SVFU_SDO_TREE,
    QUIZ_FORMATS,
    CODE_LANGS,
    CODE_LANG_TEMPLATES,
    DELIVERABLE_CHIPS,
    TRANSLIT_MAP,
    state,
    saveStoredTones,
    uiIcon,
    getCodeLangObj,
    defaultNewCourse,
    defaultNewStep,
    displayGroupName,
    renderApp,
    notify,
    currentCtxUser,
    resetTransientStepUiState,
    apiCall,
    scopeQuery,
    refreshState,
    applyServerState,
    syncUserSession,
    ensureLoaded,
    setStandalone
  } = TA;

  function legacyBlocksToMd(blocks) {
    const out = [];
    for (const b of (Array.isArray(blocks) ? blocks : [])) {
      if (!b || typeof b !== "object") continue;
      if (b.type === "p" && b.text) out.push(String(b.text));
      else if (b.type === "list" && Array.isArray(b.items)) {
        for (const it of b.items) out.push("- " + String(it));
      } else if (b.type === "callout" && b.text) {
        out.push((b.title ? `**${b.title}:** ` : "") + String(b.text));
      }
    }
    return out.join("\n\n");
  }

  let _legacyEgeConverted = null;
  function convertLegacyEgeCourses() {
    const src = Array.isArray(EGE.courses) ? EGE.courses : [];
    if (!src.length) return [];
    if (_legacyEgeConverted && _legacyEgeConverted.length === src.length) return _legacyEgeConverted;
    const invites = {
      "rus-ege": "VK-RUSEGE",
      "math-ege": "VK-MATHEGE",
      "bio-ege": "VK-BIOEGE",
      "chem-ege": "VK-CHEMEGE"
    };
    _legacyEgeConverted = src.map((c) => {
      const lessonsById = new Map((c.lessons || []).map((l) => [l.id, l]));
      const flatSteps = [];
      for (const m of (c.modules || [])) {
        for (const lid of (m.lessonIds || [])) {
          const l = lessonsById.get(lid);
          if (!l) continue;
          for (const s of (l.steps || [])) {
            const copy = Object.assign({}, s, {
              moduleId: m.id,
              module: m.title,
              moduleSubtitle: m.subtitle || "",
              topicId: l.id,
              topicCode: l.code || "",
              topicTitle: l.title || ""
            });
            if (copy.kind === "theory" && !copy.contentMd) {
              copy.contentMd = legacyBlocksToMd(copy.blocks);
            }
            flatSteps.push(copy);
          }
        }
      }
      const subj = String(c.subjectName || "Курс").trim();
      const inv = invites[c.id] || ("VK-" + String(c.id || "").toUpperCase().replace(/[^A-Z0-9]/g, ""));
      return {
        id: c.id,
        code: inv,
        inviteCode: inv,
        title: c.title || "Курс",
        subject: subj,
        categoryPath: (SVFU_SDO_DEFAULT_PATHS && SVFU_SDO_DEFAULT_PATHS[c.id]) || `ЕГЭ и ОГЭ / ${subj}`,
        description: c.subtitle || "",
        isPublished: true,
        groups: [],
        ownerId: "platform",
        templateSteps: flatSteps
      };
    });
    return _legacyEgeConverted;
  }

  function getAllCatalogCourses() {
    const out = [];
    const seen = new Set();
    const pushCourse = (c) => {
      if (!c || !c.id || seen.has(c.id)) return;
      seen.add(c.id);
      out.push(c);
    };
    (state.data.courses || []).forEach(pushCourse);
    (state.data.catalogCourses || []).forEach(pushCourse);
    convertLegacyEgeCourses().forEach(pushCourse);
    return out;
  }

  function isStudentSiteRole() {
    const ctx = typeof TA.getCtx === "function" ? TA.getCtx() : null;
    const role = ctx && ctx.ui ? ctx.ui.role : "";
    return Boolean(role && role !== "tutor");
  }

  function isCourseEditable(course) {
    if (!course) return false;
    if (isStudentSiteRole()) return false;
    if (course.isDraft || course.id === "__draft__") return true;
    if (course.ownerId === "platform") return false;
    if (state.ownerId && course.ownerId && course.ownerId !== state.ownerId) return false;
    return true;
  }

  function courseToneId(courseOrSubj, title) {
    if (courseOrSubj && typeof courseOrSubj === "object") {
      const c = courseOrSubj;
      const saved = (c.id && state.courseTones[c.id]) || c.tone;
      if (saved && COURSE_TONES.some((t) => t.id === saved)) return saved;
      courseOrSubj = c.subject || "";
      title = c.title || "";
    }
    if (COURSE_TONES.some((t) => t.id === courseOrSubj)) return courseOrSubj;
    const low = `${courseOrSubj || ""} ${title || ""}`.toLowerCase();
    if (/биолог|хим|экол|естеств/.test(low)) return "green";
    if (/матем|алгебр|геометр|физик|дизайн/.test(low)) return "violet";
    if (/анализ|данн|статист/.test(low)) return "cyan";
    if (/язык|литер|истор|бизнес|гуманитар/.test(low)) return "amber";
    return "blue";
  }

  function courseToneClass(courseOrSubj, title) {
    const tid = courseToneId(courseOrSubj, title);
    const hit = COURSE_TONES.find((t) => t.id === tid);
    return hit ? hit.cls : "cb-tone-blue";
  }

  function setCourseTone(courseId, toneId) {
    if (!courseId || !COURSE_TONES.some((t) => t.id === toneId)) return;
    state.courseTones[courseId] = toneId;
    saveStoredTones(state.courseTones);
  }

  const UNIVERSITY_GROUP_CATALOG = [
    { code: "З-Б-ИВТ-23", meta: "Бакалавриат · ИВТ · 3 курс" },
    { code: "З-Б-ИВТ-22", meta: "Бакалавриат · ИВТ · 4 курс" },
    { code: "З-Б-ИВТ-24", meta: "Бакалавриат · ИВТ · 2 курс" },
    { code: "Б-ИВТ-22", meta: "Очно · ИВТ · 4 курс" },
    { code: "Б-ИВТ-23", meta: "Очно · ИВТ · 3 курс" },
    { code: "Б-ИВТ-24", meta: "Очно · ИВТ · 2 курс" },
    { code: "Б-ПИ-22", meta: "Программная инженерия · 4 курс" },
    { code: "Б-ПИ-23", meta: "Программная инженерия · 3 курс" },
    { code: "Б-ПИ-24", meta: "Программная инженерия · 2 курс" },
    { code: "Б-ФИИТ-22", meta: "Фунд. информатика и ИТ · 4 курс" },
    { code: "Б-ФИИТ-23", meta: "Фунд. информатика и ИТ · 3 курс" },
    { code: "Б-ФИИТ-24", meta: "Фунд. информатика и ИТ · 2 курс" },
    { code: "Б-ПМИ-22", meta: "Прикладная математика · 4 курс" },
    { code: "Б-ПМИ-23", meta: "Прикладная математика · 3 курс" },
    { code: "Б-ИСТ-23", meta: "Информационные системы · 3 курс" },
    { code: "Б-ИСТ-24", meta: "Информационные системы · 2 курс" },
    { code: "М-ИВТ-24", meta: "Магистратура · ИВТ · 2 курс" },
    { code: "М-ПИ-24", meta: "Магистратура · ПИ · 2 курс" },
    { code: "М-ПМИ-25", meta: "Магистратура · ПМИ · 1 курс" }
  ];

  function normGroupKey(s) {
    return String(s || "").toLowerCase().replace(/[\s\-–—._/]+/g, "");
  }

  function groupSuggestionsCatalog(extraGroups) {
    const out = [];
    const seen = new Set();
    const pushItem = (rawCode, meta) => {
      const disp = displayGroupName(rawCode);
      if (!disp || seen.has(disp)) return;
      seen.add(disp);
      out.push({ code: disp, meta: meta || "" });
    };
    UNIVERSITY_GROUP_CATALOG.forEach((it) => pushItem(it.code, it.meta));
    for (const c of (state.data.courses || [])) {
      for (const rawG of (c.groups || [])) {
        pushItem(rawG, "Учебная группа");
      }
    }
    for (const rawG of (Array.isArray(extraGroups) ? extraGroups : [])) {
      pushItem(rawG, "Учебная группа");
    }
    return out;
  }

  function filterGroupSuggestions(query, extraGroups) {
    const cat = groupSuggestionsCatalog(extraGroups);
    const qRaw = String(query || "").trim();
    if (!qRaw) return cat;
    const qNorm = normGroupKey(qRaw);
    const qLow = qRaw.toLowerCase();
    const scored = [];
    for (let i = 0; i < cat.length; i++) {
      const it = cat[i];
      const codeNorm = normGroupKey(it.code);
      const metaLow = String(it.meta || "").toLowerCase();
      let rank = -1;
      if (qNorm && codeNorm.startsWith(qNorm)) rank = 0;
      else if (qNorm && codeNorm.includes(qNorm)) rank = 1;
      else if (metaLow.includes(qLow)) rank = 2;
      if (rank >= 0) scored.push({ it, rank, idx: i });
    }
    scored.sort((a, b) => a.rank - b.rank || a.idx - b.idx);
    return scored.map((s) => s.it);
  }

  function renderGroupPickerMenuBodyHTML(pref, draft) {
    const actPref = pref === "nc" ? "ta-nc" : "ta-ec";
    const selGroups = Array.isArray(draft && draft.groups) ? draft.groups : [];
    const selDispSet = new Set(selGroups.map((x) => displayGroupName(x)));
    const query = String((draft && draft.groupDraft) || "").trim();
    const matches = filterGroupSuggestions(query, selGroups);
    const qNorm = normGroupKey(query);
    const hasExact = qNorm && matches.some((m) => normGroupKey(m.code) === qNorm);
    const unselectedMatches = matches.filter((m) => !selDispSet.has(displayGroupName(m.code)));

    return `<div class="cb-grp-head">
        <span>Выбрано: <b>${selDispSet.size}</b></span>
        <div class="cb-grp-head-acts">
          ${unselectedMatches.length ? `<button type="button" class="cb-grp-head-btn" data-a="${actPref}-group-select-all">Выбрать все (${unselectedMatches.length})</button>` : ""}
          ${selDispSet.size ? `<button type="button" class="cb-grp-head-btn" data-a="${actPref}-group-clear-all">Снять все</button>` : ""}
        </div>
      </div>
      <div class="cb-grp-list">
        ${matches.length ? matches.map((item) => {
          const disp = displayGroupName(item.code);
          const on = selDispSet.has(disp);
          return `<button type="button" class="cb-grp-opt${on ? " is-on" : ""}" data-a="${actPref}-group-toggle" data-group="${esc(disp)}" role="option" aria-selected="${on ? "true" : "false"}"><span class="cb-grp-check">${on ? "✓" : ""}</span><span class="cb-grp-opt-info"><b>${esc(disp)}</b>${item.meta ? `<span>${esc(item.meta)}</span>` : ""}</span></button>`;
        }).join("") : (!query ? `<div class="small muted" style="padding:8px">Нет групп</div>` : "")}
      </div>
      ${(query && !hasExact) ? `<button type="button" class="cb-grp-add-opt" data-a="${actPref}-group-add">+ Добавить новую группу «${esc(query)}»</button>` : ""}
      <div class="cb-grp-foot">
        <span>Можно выбрать сразу несколько групп</span>
        <button type="button" class="cb-grp-done-btn" data-a="${actPref}-group-menu-close">Готово</button>
      </div>`;
  }

  function refreshGroupPickerDropdownDOM(pref) {
    state.groupPickerOpen = pref;
    if (typeof document === "undefined") return;
    const draft = pref === "nc" ? state.newCourse : state.editCourse;
    const combo = document.querySelector(`.cb-grp-combo[data-cb-grp-combo="${pref}"]`);
    const menu = document.getElementById(`cb-${pref}-group-menu`);
    if (combo && combo.classList) combo.classList.add("is-open");
    if (menu) {
      menu.hidden = false;
      menu.innerHTML = renderGroupPickerMenuBodyHTML(pref, draft);
    }
    const inp = document.getElementById(`cb-${pref}-group-draft`);
    if (inp && typeof inp.setAttribute === "function") inp.setAttribute("aria-expanded", "true");
    const caret = combo && combo.querySelector ? combo.querySelector(".cb-grp-caret") : null;
    if (caret && typeof caret.setAttribute === "function") caret.setAttribute("aria-expanded", "true");
  }

  function knownGroupsList() {
    const out = ["З-Б-ИВТ-23", "Б-ПИ-22"];
    const seen = new Set(out);
    for (const c of (state.data.courses || [])) {
      for (const rawG of (c.groups || [])) {
        const g = displayGroupName(rawG);
        if (g && !seen.has(g)) {
          seen.add(g);
          out.push(g);
        }
      }
    }
    return out;
  }

  function courseDisplayGroups(course) {
    const raw = Array.isArray(course && course.groups) ? course.groups : [];
    const out = [];
    const seen = new Set();
    for (const g of raw) {
      const disp = displayGroupName(g);
      if (disp && !seen.has(disp)) {
        seen.add(disp);
        out.push(disp);
      }
    }
    return out;
  }

  function toggleGroupInList(list, groupLabel) {
    const target = displayGroupName(groupLabel);
    if (!target) return Array.isArray(list) ? list : [];
    const arr = Array.isArray(list) ? list.slice() : [];
    const filtered = arr.filter((g) => displayGroupName(g) !== target);
    if (filtered.length < arr.length) return filtered;
    filtered.push(target);
    return filtered;
  }

  const STEP_TYPE_OPTIONS = [
    { kind: "theory", qtype: "", label: "Теория", icon: "book" },
    { kind: "test", qtype: "single", label: "Выбор ответа", icon: "list" },
    { kind: "test", qtype: "input", label: "Ввод ответа", icon: "inputBox" },
    { kind: "test", qtype: "match", label: "Соответствие", icon: "match" },
    { kind: "test", qtype: "order", label: "Порядок", icon: "order" },
    { kind: "test", qtype: "classify", label: "Распределение", icon: "columns" },
    { kind: "test", qtype: "gaps", label: "Пропуски в тексте", icon: "gapSlot" },
    { kind: "test", qtype: "punct", label: "Расстановка знаков", icon: "comma" },
    { kind: "code", qtype: "code", label: "Задача с кодом", icon: "code" },
    { kind: "homework", qtype: "", label: "Развёрнутый ответ / ДЗ", icon: "doc" }
  ];

  function quizFormatLabel(qtype) {
    if (qtype === "gaps") return "Пропуски в тексте";
    if (qtype === "punct") return "Расстановка знаков";
    if (qtype === "single" || qtype === "multi") return "Выбор ответа";
    const hit = QUIZ_FORMATS.find((f) => f.id === qtype);
    return hit ? hit.label : "Практика";
  }

  function stepLogicalKind(step) {
    const k = String((step && step.kind) || "theory");
    if (k === "homework") return "homework";
    if (k === "code" || ((k === "practice" || k === "test") && step && step.qtype === "code")) return "code";
    if (k === "test") return "test";
    if (k === "practice") return "practice";
    return "theory";
  }

  function isQuizKind(lk) {
    return lk === "practice" || lk === "test";
  }

  function stepKindRu(step) {
    const lk = stepLogicalKind(step);
    if (lk === "homework") return "Развёрнутый ответ / ДЗ";
    if (lk === "code") return "Задача с кодом";
    if (isQuizKind(lk)) return quizFormatLabel(step && step.qtype);
    return "Теория";
  }

  function stepKindBadgeClass(step) {
    const lk = stepLogicalKind(step);
    if (lk === "homework") return "is-homework";
    if (lk === "code") return "is-code";
    if (lk === "test") return "is-test";
    if (lk === "practice") return "is-practice";
    return "is-theory";
  }

  function stepStudentIconName(step) {
    const lk = stepLogicalKind(step);
    if (lk === "homework") return "doc";
    if (lk === "code") return "code";
    if (isQuizKind(lk)) {
      const qt = String((step && step.qtype) || "");
      if (qt === "single" || qt === "multi") return "list";
      if (qt === "input") return "inputBox";
      if (qt === "match") return "match";
      if (qt === "order") return "order";
      if (qt === "classify") return "columns";
      if (qt === "gaps") return "gapSlot";
      if (qt === "punct") return "comma";
      return "spark";
    }
    return "book";
  }

  function stepRawText(step) {
    if (!step) return "";
    if (step.prompt) return String(step.prompt);
    if (step.contentMd) return String(step.contentMd);
    if (Array.isArray(step.blocks) && step.blocks.length) {
      return step.blocks.map((b) => {
        if (!b) return "";
        if (b.text) return String(b.text);
        if (Array.isArray(b.items)) return b.items.join(" · ");
        return "";
      }).filter(Boolean).join("\n\n");
    }
    return "";
  }

  function extractTheoryBlocks(step) {
    const raw = String((step && (step.contentMd || step.body)) || "").replace(/^\n+|\n+$/g, "");
    if (step && Array.isArray(step.blocks) && step.blocks.length) {
      const hasProse = step.blocks.some((b) => b && b.type === "p" && String(b.text || "").trim());
      if (raw.trim() && !hasProse) {
        return [{ type: "p", text: raw }].concat(step.blocks);
      }
      return step.blocks;
    }
    const out = [];
    if (raw.trim()) {
      out.push({ type: "p", text: raw });
    }
    if (step && Array.isArray(step.bullets)) {
      const items = step.bullets.map((x) => String(x || "").trim()).filter(Boolean);
      if (items.length) out.push({ type: "list", items });
    }
    if (step && step.calloutText && String(step.calloutText).trim()) {
      out.push({
        type: "callout",
        tone: step.calloutTone === "warn" ? "warn" : "accent",
        title: String(step.calloutTitle || "Запомните сразу").trim(),
        text: String(step.calloutText).trim()
      });
    }
    return out;
  }

  function stripModulePrefix(rawMod) {
    return String(rawMod || "").replace(/^\s*Модуль\s+\d+\s*[·:\-–—]\s*/i, "").trim();
  }

  function normalizeCourseHierarchy(steps) {
    const list = Array.isArray(steps) ? steps : [];
    const modules = [];
    const modByKey = new Map();

    for (let i = 0; i < list.length; i++) {
      const s = list[i] || {};
      const rawModId = String(s.moduleId || "").trim();
      const strippedMod = stripModulePrefix(s.module);
      const cleanMod = rawModId ? strippedMod : (strippedMod || "Основы курса");
      const modId = rawModId || `mod-${cleanMod.toLowerCase().replace(/[^a-zа-яё0-9]+/gi, "-").slice(0, 28) || (modules.length + 1)}`;
      let mod = modByKey.get(modId);
      if (!mod) {
        mod = {
          id: modId,
          number: modules.length + 1,
          title: cleanMod,
          subtitle: String(s.moduleSubtitle || "").trim(),
          hidden: Boolean(s.moduleHidden),
          topics: [],
          topicByKey: new Map()
        };
        modules.push(mod);
        modByKey.set(modId, mod);
      } else {
        if (!mod.title && cleanMod) mod.title = cleanMod;
        if (!mod.subtitle && s.moduleSubtitle) {
          mod.subtitle = String(s.moduleSubtitle).trim();
        }
        if (s.moduleHidden) mod.hidden = true;
      }

      const rawTopicTitle = String(s.topicTitle || "").trim();
      const rawTopicId = String(s.topicId || "").trim();
      let topicKey = rawTopicId;
      let topicTitle = rawTopicTitle;
      if (!topicKey) {
        if (topicTitle) {
          topicKey = `top-${mod.id}-${topicTitle.toLowerCase().replace(/[^a-zа-яё0-9]+/gi, "-").slice(0, 24)}`;
        } else if (mod.topics.length) {
          topicKey = mod.topics[mod.topics.length - 1].id;
          topicTitle = mod.topics[mod.topics.length - 1].title;
        } else {
          topicKey = `top-${mod.id}-1`;
          topicTitle = String(s.title || "Основная тема").trim();
        }
        if (!topicTitle) topicTitle = `Тема ${mod.topics.length + 1}`;
      }

      let topic = mod.topicByKey.get(topicKey);
      if (!topic) {
        topic = {
          id: topicKey,
          moduleId: mod.id,
          moduleTitle: mod.title,
          moduleNumber: mod.number,
          moduleHidden: Boolean(mod.hidden),
          hidden: Boolean(s.topicHidden),
          number: 0,
          code: String(s.topicCode || "").trim(),
          title: topicTitle,
          steps: []
        };
        mod.topics.push(topic);
        mod.topicByKey.set(topicKey, topic);
      } else {
        if (!topic.title && topicTitle) topic.title = topicTitle;
        if (s.topicHidden) topic.hidden = true;
      }
      topic.steps.push({ step: s, flatIdx: i });
    }

    const allTopics = [];
    let tNum = 1;
    for (const mod of modules) {
      delete mod.topicByKey;
      for (const t of mod.topics) {
        t.number = tNum;
        t.moduleHidden = Boolean(mod.hidden);
        t.effectiveHidden = Boolean(mod.hidden || t.hidden);
        if (!t.code) t.code = `№${tNum}`;
        allTopics.push(t);
        tNum++;
      }
    }
    return { modules, topics: allTopics };
  }

  function filterVisibleHierarchy(hier) {
    const srcMods = (hier && Array.isArray(hier.modules)) ? hier.modules : [];
    const visMods = [];
    const visTopics = [];
    let tNum = 1;
    for (const mod of srcMods) {
      if (!mod || mod.hidden) continue;
      const openTopics = (mod.topics || []).filter((t) => t && !t.hidden);
      if (!openTopics.length) continue;
      const mNum = visMods.length + 1;
      const clonedTopics = openTopics.map((t) => {
        const cloned = Object.assign({}, t, {
          moduleNumber: mNum,
          number: tNum,
          moduleHidden: false,
          effectiveHidden: false
        });
        tNum += 1;
        visTopics.push(cloned);
        return cloned;
      });
      visMods.push(Object.assign({}, mod, {
        number: mNum,
        hidden: false,
        topics: clonedTopics
      }));
    }
    return { modules: visMods, topics: visTopics };
  }

  function findTopicInHierarchy(hier, topicId) {
    if (!hier || !Array.isArray(hier.topics)) return null;
    return hier.topics.find((t) => t.id === topicId) || null;
  }

  function resolveTopicNavContext(hier, topic, stepIdx) {
    const topics = (hier && Array.isArray(hier.topics)) ? hier.topics : [];
    const topicPos = topic ? topics.findIndex((t) => t.id === topic.id) : -1;
    const stepsList = (topic && Array.isArray(topic.steps)) ? topic.steps : [];
    const prevTopic = topicPos > 0 ? topics[topicPos - 1] : null;
    const nextTopic = (topicPos >= 0 && topicPos < topics.length - 1) ? topics[topicPos + 1] : null;
    const hasPrevStep = stepIdx > 0;
    const hasNextStep = stepIdx < stepsList.length - 1;
    const hasPrev = hasPrevStep || Boolean(prevTopic);
    const hasNext = hasNextStep || Boolean(nextTopic);
    const nextCrossesModule = Boolean(!hasNextStep && nextTopic && topic && nextTopic.moduleId !== topic.moduleId);
    const prevCrossesModule = Boolean(!hasPrevStep && prevTopic && topic && prevTopic.moduleId !== topic.moduleId);

    let nextFootLabel = "Следующий";
    let nextCardLabel = "";
    let nextTitle = "";
    if (hasNextStep) {
      nextCardLabel = "Следующий шаг";
    } else if (nextCrossesModule) {
      nextFootLabel = `Модуль ${nextTopic.moduleNumber}`;
      nextCardLabel = `К модулю ${nextTopic.moduleNumber}`;
      nextTitle = `Модуль ${nextTopic.moduleNumber}${nextTopic.moduleTitle ? " · " + nextTopic.moduleTitle : ""} — ${nextTopic.title || "Тема"}`;
    } else if (nextTopic) {
      nextFootLabel = "Следующая тема";
      nextCardLabel = "Следующая тема";
      nextTitle = `Следующая тема: ${nextTopic.title || "Без названия"}`;
    }

    let prevFootLabel = "Предыдущий";
    let prevTitle = "";
    if (!hasPrevStep && prevCrossesModule) {
      prevFootLabel = `Модуль ${prevTopic.moduleNumber}`;
      prevTitle = `Модуль ${prevTopic.moduleNumber}${prevTopic.moduleTitle ? " · " + prevTopic.moduleTitle : ""} — ${prevTopic.title || "Тема"}`;
    } else if (!hasPrevStep && prevTopic) {
      prevFootLabel = "Предыдущая тема";
      prevTitle = `Предыдущая тема: ${prevTopic.title || "Без названия"}`;
    }

    return {
      topicPos,
      prevTopic,
      nextTopic,
      hasPrevStep,
      hasNextStep,
      hasPrev,
      hasNext,
      nextCrossesModule,
      prevCrossesModule,
      nextFootLabel,
      nextCardLabel,
      nextTitle,
      prevFootLabel,
      prevTitle
    };
  }

  function formatRichTextHTML(rawText) {
    if (EGE.utils && typeof EGE.utils.rich === "function") {
      return EGE.utils.rich(rawText);
    }
    return esc(String(rawText || ""))
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/\+\+([^\s+](?:[\s\S]*?[^\s+])?)\+\+/g, "<u>$1</u>")
      .replace(/~~([^\s~](?:[\s\S]*?[^\s~])?)~~/g, "<s>$1</s>")
      .replace(/`([^`]+?)`/g, "<code>$1</code>");
  }

  function renderMarkdownBodyHTML(rawText) {
    if (EGE.utils && typeof EGE.utils.richBlocks === "function") {
      return EGE.utils.richBlocks(rawText);
    }
    const clean = String(rawText || "").trim();
    return clean ? `<p class="crs-p">${formatRichTextHTML(clean)}</p>` : "";
  }

  function compileMatchData(pairs) {
    const clean = (Array.isArray(pairs) ? pairs : [])
      .map((p) => ({ l: String((p && p.l) || "").trim(), r: String((p && p.r) || "").trim() }))
      .filter((p) => p.l && p.r);
    const n = clean.length;
    if (!n) return { l: [], r: [], answer: [], pairs: [] };
    if (n === 1) return { l: [clean[0].l], r: [clean[0].r], answer: [0], pairs: clean };
    const r = clean.map((_, j) => clean[(j + 1) % n].r);
    const answer = clean.map((_, i) => (i - 1 + n) % n);
    return { l: clean.map((p) => p.l), r, answer, pairs: clean };
  }

  function compileOrderData(items) {
    const clean = (Array.isArray(items) ? items : []).map((x) => String(x || "").trim()).filter(Boolean);
    const n = clean.length;
    if (!n) return { o: [], answer: [], orderCorrect: [] };
    if (n === 1) return { o: [clean[0]], answer: [0], orderCorrect: clean };
    const o = clean.map((_, j) => clean[(j + 1) % n]);
    const answer = clean.map((_, k) => (k - 1 + n) % n);
    return { o, answer, orderCorrect: clean };
  }

  function extractMatchPairs(step) {
    if (Array.isArray(step && step.pairs) && step.pairs.length) {
      return step.pairs.map((p) => ({ l: String(p.l || ""), r: String(p.r || "") }));
    }
    const l = Array.isArray(step && step.l) ? step.l : [];
    const r = Array.isArray(step && step.r) ? step.r : [];
    const ans = Array.isArray(step && step.answer) ? step.answer : [];
    if (l.length) {
      return l.map((leftText, i) => ({
        l: String(leftText || ""),
        r: String((r[ans[i]] != null ? r[ans[i]] : r[i]) || "")
      }));
    }
    return [{ l: "", r: "" }, { l: "", r: "" }];
  }

  function extractOrderItems(step) {
    if (Array.isArray(step && step.orderCorrect) && step.orderCorrect.length) {
      return step.orderCorrect.map((x) => String(x || ""));
    }
    const o = Array.isArray(step && step.o) ? step.o : [];
    const ans = Array.isArray(step && step.answer) ? step.answer : [];
    if (o.length && ans.length === o.length) {
      return ans.map((idx) => String(o[idx] != null ? o[idx] : ""));
    }
    if (o.length) return o.map((x) => String(x || ""));
    return ["", "", ""];
  }

  function buildPresetSteps(presetId, title) {
    const cleanTitle = String(title || "Новый курс").trim() || "Новый курс";
    if (presetId === "empty") return [];
    const uid = Date.now().toString(36);
    const mod1Id = `mod-${uid}-1`;
    const top1Id = `top-${uid}-1`;
    const mod1Title = "Основы курса";
    const mod1Sub = "Теория и закрепление базы";
    const top1Title = `Введение: ${cleanTitle}`;
    const base = [
      {
        id: `st-th-${uid}-1`,
        kind: "theory",
        moduleId: mod1Id,
        module: mod1Title,
        moduleSubtitle: mod1Sub,
        topicId: top1Id,
        topicCode: "№1",
        topicTitle: top1Title,
        badge: "Теория · Блок 1",
        title: `Ключевые понятия темы «${cleanTitle}»`,
        blocks: [
          { type: "p", text: "Коротко сформулируйте цель урока и объясните главное правило простыми словами." },
          {
            type: "list",
            items: [
              "**Базовое определение.** Что именно изучает тема и где это применяется.",
              "**Рабочий алгоритм.** Пошаговый ориентир, на который ученик опирается в практике."
            ]
          },
          {
            type: "callout",
            tone: "accent",
            title: "Запомните сразу",
            text: "**Главный ориентир урока** — добавьте сюда 1–2 ключевые формулы, правила или частые ловушки."
          }
        ],
        contentMd: "Коротко сформулируйте цель урока и объясните главное правило простыми словами."
      },
      {
        id: `st-pr-${uid}-2`,
        kind: "practice",
        qtype: "single",
        moduleId: mod1Id,
        module: mod1Title,
        moduleSubtitle: mod1Sub,
        topicId: top1Id,
        topicCode: "№1",
        topicTitle: top1Title,
        badge: "Мини-практика 1",
        title: "Мини-проверка понимания темы",
        prompt: "Какое утверждение точнее всего описывает основную идею первого урока?",
        options: ["Ключевой принцип темы сформулирован верно", "Второстепенная деталь без основания", "Несвязанный факт"],
        answer: 0,
        explain: "Верный ответ сразу подсвечивается ученику с коротким разбором."
      },
      {
        id: `st-ts-${uid}-3`,
        kind: "test",
        qtype: "multi",
        moduleId: mod1Id,
        module: mod1Title,
        moduleSubtitle: mod1Sub,
        topicId: top1Id,
        topicCode: "№1",
        topicTitle: top1Title,
        badge: "Тест 1",
        title: "Контрольный тест по теме",
        prompt: "Отметьте ВСЕ верные утверждения по изученному материалу:",
        options: [
          "Ключевое правило проверено на примере",
          "Исключения не имеют значения",
          "Разбор ошибок помогает закрепить тему"
        ],
        answer: [0, 2],
        explain: "После нажатия «Проверить ответ» ученик увидит зелёные и красные маркеры вариантов и разбор."
      }
    ];
    if (presetId === "intensive") {
      const mod2Id = `mod-${uid}-2`;
      const top2Id = `top-${uid}-2`;
      const mod2Title = "Практика и контроль";
      const mod2Sub = "Сопоставление и итоговое задание";
      const top2Title = "Применение на практике";
      const m = compileMatchData([
        { l: "Понятие А", r: "Определение А" },
        { l: "Понятие Б", r: "Определение Б" },
        { l: "Понятие В", r: "Определение В" }
      ]);
      base.push({
        id: `st-pr-${uid}-4`,
        kind: "practice",
        qtype: "match",
        moduleId: mod2Id,
        module: mod2Title,
        moduleSubtitle: mod2Sub,
        topicId: top2Id,
        topicCode: "№2",
        topicTitle: top2Title,
        badge: "Мини-практика 2",
        title: "Закрепление терминов по парам",
        prompt: "Сопоставьте каждое понятие слева с подходящим определением справа:",
        l: m.l,
        r: m.r,
        answer: m.answer,
        pairs: m.pairs,
        explain: "Вы можете заменить пары на свои примеры из предмета в 2 клика."
      });
      base.push({
        id: `st-hw-${uid}-5`,
        kind: "homework",
        moduleId: mod2Id,
        module: mod2Title,
        moduleSubtitle: mod2Sub,
        topicId: top2Id,
        topicCode: "№2",
        topicTitle: top2Title,
        badge: "Задание",
        title: "Итоговое практическое задание",
        deliverableFormat: "",
        contentMd: "Выполните практическое задание по разобранной теме и прикрепите решение."
      });
    }
    return base;
  }

  function isAnyDeliverableFormat(raw) {
    const s = String(raw || "").trim().toLowerCase();
    return !s || s === "любой" || s === "любой формат";
  }

  function parseDeliverableParts(raw) {
    if (isAnyDeliverableFormat(raw)) return [];
    return String(raw || "")
      .split(/\s*,\s*/)
      .map((s) => s.trim())
      .filter((s) => s && !isAnyDeliverableFormat(s));
  }

  function normalizeDeliverableToken(val) {
    const clean = String(val || "").trim();
    if (clean.toLowerCase() === "файл") return "Любой файл";
    return clean;
  }

  function isDeliverableChipActive(raw, chipVal) {
    if (isAnyDeliverableFormat(chipVal)) return isAnyDeliverableFormat(raw);
    const target = normalizeDeliverableToken(chipVal).toLowerCase();
    return parseDeliverableParts(raw).some((p) => normalizeDeliverableToken(p).toLowerCase() === target);
  }

  function toggleDeliverableFormat(currentRaw, chipVal) {
    const picked = normalizeDeliverableToken(chipVal);
    if (!picked || isAnyDeliverableFormat(picked)) return "";
    const parts = parseDeliverableParts(currentRaw);
    const lower = picked.toLowerCase();
    const idx = parts.findIndex((p) => normalizeDeliverableToken(p).toLowerCase() === lower);
    if (idx >= 0) parts.splice(idx, 1);
    else parts.push(picked);
    return parts.join(", ");
  }

  function syncDeliverableChipsDOM(rawVal) {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    const chips = document.querySelectorAll('.cb-pick-chip[data-a="ta-ns-deliv-pick"]');
    if (!chips || !chips.length) return;
    chips.forEach((btn) => {
      const ch = (btn.dataset && btn.dataset.val) || "";
      const on = isDeliverableChipActive(rawVal, ch);
      if (btn.classList && typeof btn.classList.toggle === "function") btn.classList.toggle("is-on", on);
      if (typeof btn.setAttribute === "function") btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function normalizeDeadlineDateIso(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    let y = 0;
    let m = 0;
    let d = 0;
    const isoM = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
    if (isoM) {
      y = Number(isoM[1]);
      m = Number(isoM[2]);
      d = Number(isoM[3]);
    } else {
      const ruM = s.match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})/);
      if (!ruM) return "";
      d = Number(ruM[1]);
      m = Number(ruM[2]);
      y = Number(ruM[3]);
    }
    if (y < 1900 || y > 2100 || m < 1 || m > 12 || d < 1 || d > 31) return "";
    return `${String(y).padStart(4, "0")}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  }

  function formatDeadlineDateRu(raw) {
    const iso = normalizeDeadlineDateIso(raw);
    if (iso) {
      const parts = iso.split("-");
      return `${parts[2]}.${parts[1]}.${parts[0]}`;
    }
    return String(raw || "").trim();
  }

  function stepPreviewKey(step, idx) {
    return `${String((step && step.id) || "st")}:${Number(idx) || 0}`;
  }

  function initPreviewAttempt(step) {
    const lk = stepLogicalKind(step);
    const qt = (step && step.qtype) || "single";
    if (lk === "homework") {
      return {
        files: [],
        uploading: false,
        uploadName: "",
        uploadPct: 0,
        uploadStats: "",
        checked: false,
        ok: false
      };
    }
    if (lk === "code") {
      const starter = String((step && step.starterCode) || "");
      return {
        code: starter,
        seedStarter: starter,
        dirty: false,
        running: false,
        results: null,
        runError: "",
        checked: false,
        ok: false,
        submitted: false
      };
    }
    if (!isQuizKind(lk)) return { checked: false, ok: false };
    if (qt === "multi") return { picks: [], checked: false, ok: false };
    if (qt === "input") return { input: "", checked: false, ok: false };
    if (qt === "match") {
      const len = Array.isArray(step.l) ? step.l.length : 0;
      return { pairs: Array.from({ length: len }, () => -1), checked: false, ok: false };
    }
    if (qt === "order") return { order: [], checked: false, ok: false };
    if (qt === "gaps") {
      const m = String((step && step.text) || "").match(/\{\{\d+\}\}/g);
      const len = m ? m.length : (Array.isArray(step && step.answer) ? step.answer.length : 0);
      return { gaps: Array.from({ length: len }, () => ""), activeSlot: 0, checked: false, ok: false };
    }
    if (qt === "punct") return { digits: [], checked: false, ok: false };
    if (qt === "classify") {
      const len = Array.isArray(step.rows) ? step.rows.length : 0;
      return { cats: Array.from({ length: len }, () => -1), checked: false, ok: false };
    }
    return { pick: null, checked: false, ok: false };
  }

  function findStepByPreviewKey(pKey) {
    if (pKey === "__live__") return buildStepPayloadFromEditor();
    const allCourses = getAllCatalogCourses();
    const cur = getActiveStudioCourse() || allCourses.find((c) => c.id === state.activeCourseId);
    const steps = cur ? (cur.templateSteps || []) : [];
    const foundIdx = steps.findIndex((s, i) => stepPreviewKey(s, i) === pKey);
    return foundIdx >= 0 ? steps[foundIdx] : null;
  }

  function previewStepDoneKey(courseId, step, flatIdx) {
    return `${String(courseId || "__draft__")}::${stepPreviewKey(step, flatIdx)}`;
  }

  function markPreviewStepDone(courseId, step, flatIdx, status) {
    if (!step) return;
    if (!state.previewDoneMap || typeof state.previewDoneMap !== "object") {
      state.previewDoneMap = {};
    }
    state.previewDoneMap[previewStepDoneKey(courseId, step, flatIdx)] = status || "done";
    if (typeof TA.saveStoredPreviewDone === "function") {
      TA.saveStoredPreviewDone(state.previewDoneMap, state.lastUserId);
    }
  }

  function findPreviewStepRefByKey(pKey) {
    const allCourses = getAllCatalogCourses();
    const cur = getActiveStudioCourse() || allCourses.find((c) => c.id === state.activeCourseId);
    if (!cur) return null;
    const courseId = cur.id || "__draft__";
    const steps = cur.templateSteps || [];
    if (pKey === "__live__") {
      if (state.courseTopicId) {
        const hier = normalizeCourseHierarchy(steps);
        const topic = findTopicInHierarchy(hier, state.courseTopicId);
        if (topic && Array.isArray(topic.steps) && topic.steps.length) {
          const sIdx = Math.max(0, Math.min(topic.steps.length - 1, Number(state.courseStepIdx) || 0));
          const ref = topic.steps[sIdx];
          if (ref) return { courseId, step: ref.step, flatIdx: ref.flatIdx };
        }
      }
      const flatIdx = Number(state.editingStepIdx);
      if (Number.isInteger(flatIdx) && flatIdx >= 0 && steps[flatIdx]) {
        return { courseId, step: steps[flatIdx], flatIdx };
      }
      return null;
    }
    const foundIdx = steps.findIndex((s, i) => stepPreviewKey(s, i) === pKey);
    return foundIdx >= 0 ? { courseId, step: steps[foundIdx], flatIdx: foundIdx } : null;
  }

  function markPreviewKeyDone(pKey, status) {
    const ref = findPreviewStepRefByKey(pKey);
    if (!ref) return;
    markPreviewStepDone(ref.courseId, ref.step, ref.flatIdx, status);
  }

  function isPreviewStepDone(courseId, step, flatIdx) {
    if (!step) return false;
    const doneMap = state.previewDoneMap || {};
    if (doneMap[previewStepDoneKey(courseId, step, flatIdx)]) return true;
    const att = state.previewAttempts && state.previewAttempts[stepPreviewKey(step, flatIdx)];
    return Boolean(att && att.checked && att.ok);
  }

  function markCurrentPreviewTheoryViewed() {
    if (!state.coursePreviewMode && state.courseTopicMode !== "preview") return;
    const cur = getActiveStudioCourse();
    if (!cur || !state.courseTopicId) return;
    const rawHier = normalizeCourseHierarchy(cur.templateSteps || []);
    const hier = state.coursePreviewMode ? filterVisibleHierarchy(rawHier) : rawHier;
    const topic = findTopicInHierarchy(hier, state.courseTopicId);
    if (!topic || !Array.isArray(topic.steps) || !topic.steps.length) return;
    const sIdx = Math.max(0, Math.min(topic.steps.length - 1, Number(state.courseStepIdx) || 0));
    const ref = topic.steps[sIdx];
    if (ref && stepLogicalKind(ref.step) === "theory") {
      markPreviewStepDone(cur.id, ref.step, ref.flatIdx, "viewed");
    }
  }

  function normalizePreviewInput(val) {
    return String(val == null ? "" : val).trim().toLowerCase().replace(/\s+/g, " ");
  }

  function checkPreviewInputMatch(userVal, expected) {
    const normU = normalizePreviewInput(userVal);
    if (!normU) return false;
    const rawList = Array.isArray(expected)
      ? expected
      : String(expected == null ? "" : expected).split(/\s*;\s*/).filter(Boolean);
    const numU = Number(normU.replace(",", "."));
    return rawList.some((cand) => {
      const nc = normalizePreviewInput(cand);
      if (nc === normU) return true;
      const numC = Number(nc.replace(",", "."));
      return Number.isFinite(numU) && Number.isFinite(numC) && nc !== "" && normU !== "" && Math.abs(numU - numC) <= 0.0001;
    });
  }

  function isPreviewReady(step, att) {
    if (!step || !att || att.checked) return false;
    const qt = step.qtype || "single";
    if (qt === "single") return Number.isInteger(att.pick) && att.pick >= 0;
    if (qt === "multi") return Array.isArray(att.picks) && att.picks.length > 0;
    if (qt === "input") return String(att.input || "").trim().length > 0;
    if (qt === "match") return Array.isArray(att.pairs) && att.pairs.length > 0 && att.pairs.every((v) => Number.isInteger(v) && v >= 0);
    if (qt === "order") return Array.isArray(att.order) && Array.isArray(step.o) && att.order.length === step.o.length;
    if (qt === "gaps") return Array.isArray(att.gaps) && att.gaps.length > 0 && att.gaps.every((g) => String(g || "").trim().length > 0);
    if (qt === "punct") return Boolean(step.allowEmpty) || (Array.isArray(att.digits) && att.digits.length > 0);
    if (qt === "classify") return Array.isArray(att.cats) && att.cats.length > 0 && att.cats.every((v) => Number.isInteger(v) && v >= 0);
    return false;
  }

  function evaluatePreviewStep(step, att) {
    const qt = (step && step.qtype) || "single";
    if (qt === "single") return att.pick === Number(step.answer);
    if (qt === "multi") {
      const got = Array.from(new Set(att.picks || [])).sort((a, b) => a - b);
      const exp = Array.from(new Set(Array.isArray(step.answer) ? step.answer.map(Number) : [Number(step.answer)])).sort((a, b) => a - b);
      return got.length === exp.length && got.every((v, i) => v === exp[i]);
    }
    if (qt === "input") {
      const expected = (Array.isArray(step.accept) && step.accept.length) ? step.accept : step.answer;
      return checkPreviewInputMatch(att.input, expected);
    }
    if (qt === "match") {
      const exp = Array.isArray(step.answer) ? step.answer : [];
      return exp.length > 0 && exp.every((v, i) => att.pairs[i] === Number(v));
    }
    if (qt === "order") {
      const exp = Array.isArray(step.answer) ? step.answer : [];
      return Array.isArray(att.order) && att.order.length === exp.length && exp.every((v, i) => att.order[i] === Number(v));
    }
    if (qt === "gaps") {
      const exp = Array.isArray(step.answer) ? step.answer : [];
      const got = Array.isArray(att.gaps) ? att.gaps : [];
      const normGap = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/\s+/g, "");
      return exp.length > 0 && got.length === exp.length && exp.every((v, i) => normGap(got[i]) === normGap(v));
    }
    if (qt === "punct") {
      const exp = Array.from(new Set((Array.isArray(step.answer) ? step.answer : []).map(Number))).sort((a, b) => a - b);
      const got = Array.from(new Set((Array.isArray(att.digits) ? att.digits : []).map(Number))).sort((a, b) => a - b);
      return got.length === exp.length && got.every((v, i) => v === exp[i]);
    }
    if (qt === "classify") {
      const rows = Array.isArray(step.rows) ? step.rows : [];
      return rows.length > 0 && rows.every((r, i) => att.cats[i] === Number(r.answer));
    }
    return false;
  }

  function quizPromptHintRu(step) {
    const qt = (step && step.qtype) || "single";
    if (qt === "single") return "Выберите один правильный вариант";
    if (qt === "multi") return "Выберите все правильные варианты";
    if (qt === "input") return "Введите ответ в поле ниже (регистр не важен)";
    if (qt === "match") return "Нажмите цифру правого столбца напротив каждой строки слева";
    if (qt === "order") return "Нажимайте пункты в нужном порядке 1 → 2 → 3 → …";
    if (qt === "gaps") return "Нажмите на пропуск в тексте и выберите подходящую вставку ниже";
    if (qt === "punct") return "Нажимайте прямо на цифры в предложении, где должна стоять запятая";
    if (qt === "classify") return "Выберите категорию для каждой строки";
    return "";
  }

  function renderTheoryBlocksHTML(step) {
    const blocks = extractTheoryBlocks(step);
    if (!blocks.length) {
      return `<p class="crs-p">Добавьте основной текст теории, ключевые пункты и памятку «Запомните сразу».</p>`;
    }
    const html = blocks.map((b) => {
      if (!b || typeof b !== "object") return "";
      if (b.type === "p") {
        return renderMarkdownBodyHTML(b.text || "");
      }
      if (b.type === "list" && Array.isArray(b.items)) {
        const items = b.items.map((x) => String(x || "").trim()).filter(Boolean);
        if (!items.length) return "";
        return `<ul class="theory">${items.map((it) => `<li>${formatRichTextHTML(it)}</li>`).join("")}</ul>`;
      }
      if (b.type === "callout") {
        const isWarn = b.tone === "warn";
        const body = renderMarkdownBodyHTML(b.text || "");
        return `<div class="crs-callout${isWarn ? " is-warn" : ""}">
          ${b.title ? `<div class="crs-callout-title">${uiIcon(isWarn ? "alert" : "hint")}<span>${esc(b.title)}</span></div>` : ""}
          <div class="crs-callout-body">${body || "<p>Добавьте ключевую подсказку для быстрого запоминания.</p>"}</div>
        </div>`;
      }
      if (b.type === "table" && Array.isArray(b.headers) && Array.isArray(b.rows)) {
        return `<div class="qtbl-wrap"><table class="qtbl"><thead><tr>${b.headers.map((h) => `<th>${formatRichTextHTML(h)}</th>`).join("")}</tr></thead><tbody>${b.rows.map((row) => `<tr>${row.map((cell) => `<td>${formatRichTextHTML(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      }
      return "";
    }).join("");
    const videoHTML = step && step.videoUrl
      ? `<a class="cb-prev-link" href="${esc(step.videoUrl)}" target="_blank" rel="noopener">Материал по ссылке: ${esc(step.videoUrl)}</a>`
      : "";
    return `<div class="crs-theory-body">${html}${videoHTML}</div>`;
  }

  function renderHwFileChipsHTML(list, delAction, extraAttr, clsName) {
    const items = Array.isArray(list) ? list : [];
    if (!items.length) return "";
    const wrapCls = clsName || "cb-mat-file-chips";
    return `<div class="${wrapCls}">${items.map((f, fIdx) => {
      const dlHref = TA.buildFileDownloadUrl ? TA.buildFileDownloadUrl(f.url, f.name) : String(f.url || "");
      const delBtn = delAction
        ? `<button type="button" class="cb-mat-file-del" data-a="${esc(delAction)}"${extraAttr || ""} data-idx="${fIdx}" aria-label="Удалить файл">${uiIcon("close")}</button>`
        : "";
      return `<span class="cb-mat-file-chip">${uiIcon("paperclip")}<a class="cb-mat-file-name" href="${esc(dlHref)}" target="_blank" rel="noopener" download="${esc(f.name || "file")}">${esc(f.name || "Файл")}</a>${f.sizeLabel ? `<span class="small muted">${esc(f.sizeLabel)}</span>` : ""}${delBtn}</span>`;
    }).join("")}</div>`;
  }

  function renderStudentStepCardHTML(step, pKey, opts) {
    if (!step) return "";
    opts = opts || {};
    const lk = stepLogicalKind(step);
    const hasNext = !!opts.hasNext;
    const hasNextStep = opts.hasNextStep !== undefined ? !!opts.hasNextStep : hasNext;
    const nextCardLabel = String(opts.nextCardLabel || "Следующий шаг");
    const isDone = !!opts.isDone;
    const isLiveDraft = !!opts.isLiveDraft;
    const nextAction = opts.nextAction || "ta-topic-step-next";

    if (lk === "theory") {
      let btnLabel = isDone ? "Тема просмотрена" : "Завершить тему";
      if (hasNextStep) {
        btnLabel = isDone ? "Дальше к практике" : "Понятно, дальше к практике";
      } else if (hasNext) {
        btnLabel = nextCardLabel;
      }
      return `<article class="card pad-lg crs-step-card">
        ${isDone ? `<div class="crs-step-head"><span class="crs-done-chip">${uiIcon("check")}<span>Просмотрено</span></span></div>` : ""}
        <h3 class="crs-step-title">${esc(step.title || "Теоретический блок")}</h3>
        ${renderTheoryBlocksHTML(step)}
        <div class="crs-step-actions">
          <button type="button" class="btn primary" data-a="${esc(nextAction)}"${isLiveDraft ? ' data-preview-demo="1"' : ""}><span>${esc(btnLabel)}</span>${uiIcon("arrow")}</button>
        </div>
      </article>`;
    }

    if (lk === "homework") {
      const rawBody = stepRawText(step);
      const isAuto = step.checkMode === "auto";
      const deadlineLabel = formatDeadlineDateRu(step.deadline);
      let att = state.previewAttempts[pKey];
      if (!att || !Array.isArray(att.files)) {
        att = initPreviewAttempt(step);
        state.previewAttempts[pKey] = att;
      }
      const hwFiles = Array.isArray(att.files) ? att.files : [];
      const hwChipsHtml = renderHwFileChipsHTML(hwFiles, "ta-prev-hw-file-del", ` data-pkey="${esc(pKey)}"`, "cb-mat-file-chips cb-hw-file-chips");
      const teacherFilesHtml = renderHwFileChipsHTML(step.files, "", "", "cb-mat-file-chips cb-hw-task-files");
      const hwProgressHtml = att.uploading
        ? `<div class="cb-mat-upload-progress cb-hw-upload-bar">
            <div class="cb-mat-upload-meta"><span>Загрузка ${esc(att.uploadName || "файла")}…</span><b class="num">${esc(String(att.uploadPct || 0))}%</b></div>
            <div class="cb-mat-upload-track"><span style="width:${Math.max(4, Number(att.uploadPct) || 0)}%"></span></div>
            ${att.uploadStats ? `<div class="small muted">${esc(att.uploadStats)}</div>` : ""}
          </div>`
        : "";
      const hwUploadHtml = `<div class="cb-hw-submit cb-hw-drop${att.uploading ? " is-busy" : ""}" data-cb-prev-hw-drop="1" data-pkey="${esc(pKey)}">
        <input type="file" multiple id="cb-prev-hw-file-${esc(pKey)}" data-cb-prev-hw-upload="1" data-pkey="${esc(pKey)}" hidden>
        <div class="cb-hw-submit-bar">
          <div class="cb-mat-drop-info">
            ${uiIcon("paperclip")}
            <span><b>Любой файл до 5 ГБ</b> <span class="muted">· перетащите сюда или выберите</span></span>
          </div>
          <button type="button" class="btn soft sm cb-hw-attach-btn" data-a="ta-prev-hw-file-pick" data-pkey="${esc(pKey)}"${att.uploading ? " disabled" : ""}><span>${att.uploading ? "Загрузка…" : "Добавить файл"}</span></button>
        </div>
        ${hwProgressHtml}${hwChipsHtml}
      </div>`;
      const doneBtnLabel = hwFiles.length ? "Сдать задание" : "Отметить выполненным";
      const hwActions = !isDone
        ? `<div class="crs-step-actions">
            <button type="button" class="btn primary" data-a="ta-prev-hw-done" data-pkey="${esc(pKey)}"${att.uploading ? " disabled" : ""}>${uiIcon("check")}<span>${doneBtnLabel}</span></button>
          </div>`
        : (hasNext
          ? `<div class="crs-step-actions">
              <button type="button" class="btn primary" data-a="${esc(nextAction)}"><span>${esc(nextCardLabel)}</span>${uiIcon("arrow")}</button>
            </div>`
          : "");
      return `<article class="card pad-lg crs-step-card">
        <div class="cb-hw-title-row">
          <h3 class="crs-step-title">${esc(step.title || "Практическое задание")}</h3>
          ${(isDone || deadlineLabel) ? `<div class="cb-hw-title-badges">
            ${isDone ? `<span class="crs-done-chip">${uiIcon("check")}<span>Выполнено</span></span>` : ""}
            ${deadlineLabel ? `<span class="ta-pill is-warn cb-hw-deadline">Срок: ${esc(deadlineLabel)}</span>` : ""}
          </div>` : ""}
        </div>
        <div class="crs-theory-body">
          <div class="cb-prev-meta"><span class="cb-mini-chip${isAuto ? " is-auto" : " is-manual"}">${isAuto ? "Автопроверка задания" : "Ручная проверка · попадёт в «Проверка»"}</span></div>
          ${renderMarkdownBodyHTML(rawBody || "Описание и требования к выполнению задания.")}
          ${teacherFilesHtml}
          ${step.rubricText ? `<div class="crs-callout"><div class="crs-callout-title">${uiIcon("list")}<span>Критерии оценки</span></div><div class="crs-callout-body"><p>${formatRichTextHTML(step.rubricText)}</p></div></div>` : ""}
        </div>
        ${hwUploadHtml}
        ${hwActions}
      </article>`;
    }

    if (lk === "code") {
      const rawBody = stepRawText(step);
      const langObj = getCodeLangObj(step.lang);
      const tests = Array.isArray(step.tests)
        ? step.tests.filter((t) => t && (String(t.stdin || "").trim() || String(t.expected || "").trim()))
        : [];
      const openTests = tests.filter((t) => !t.hidden);
      const hiddenCount = tests.length - openTests.length;
      const starterNow = String(step.starterCode || "");
      let att = state.previewAttempts[pKey];
      if (!att || typeof att.code !== "string") {
        att = initPreviewAttempt(step);
        state.previewAttempts[pKey] = att;
      } else if (!att.dirty && att.seedStarter !== starterNow) {
        att.code = starterNow;
        att.seedStarter = starterNow;
      }

      const exHtml = openTests.length
        ? `<div class="qtbl-wrap crs-code-examples"><table class="qtbl"><thead><tr><th>Ввод (stdin)</th><th>Ожидаемый вывод</th></tr></thead><tbody>${openTests.map((t) => `<tr><td><pre class="crs-pre">${esc(String(t.stdin || "").trim() || "—")}</pre></td><td><pre class="crs-pre">${esc(String(t.expected || "").trim() || "—")}</pre></td></tr>`).join("")}</tbody></table></div>${hiddenCount > 0 ? `<div class="small muted">+ ${hiddenCount} ${ruPlur(hiddenCount, "скрытый тест", "скрытых теста", "скрытых тестов")} при автопроверке</div>` : ""}`
        : `<div class="small muted">Открытых тест-кейсов пока нет${hiddenCount > 0 ? ` (скрытых при проверке: ${hiddenCount})` : ""}.</div>`;

      const ideActions = `${step.solutionCode ? `<button type="button" class="cb-code-ide-btn" data-a="ta-prev-code-fill-sol" data-pkey="${esc(pKey)}" data-cb-tip="Быстрая проверка эталонного решения" aria-label="Подставить эталон">${uiIcon("spark")}<span>Эталон</span></button>` : ""}<button type="button" class="cb-code-ide-btn" data-a="ta-prev-code-reset" data-pkey="${esc(pKey)}" data-cb-tip="Вернуть стартовый шаблон"${att.running ? " disabled" : ""}>${uiIcon("repeat")}<span>Сбросить</span></button>`;
      const ideHtml = TA.renderCodeIdeHTML({
        id: `cb-prev-code-${esc(pKey)}`,
        inputKey: "prevCode",
        ideRole: "preview",
        pkey: pKey,
        langId: langObj.id,
        label: "Ваш код",
        value: att.code,
        disabled: !!att.running,
        placeholder: "# Напишите решение задачи...",
        headerActionsHtml: ideActions,
        minRows: 6
      });

      const hasCode = String(att.code || "").trim().length > 0;
      const runDisabled = att.running || !hasCode || (langObj.runnable && !tests.length);
      const primaryActHtml = langObj.runnable
        ? `<button type="button" class="btn primary" data-a="ta-prev-code-run" data-pkey="${esc(pKey)}"${runDisabled ? " disabled" : ""}>${uiIcon("play")}<span>${att.running ? "Выполняется…" : "Запустить и проверить"}</span></button>`
        : `<button type="button" class="btn primary" data-a="ta-prev-code-submit" data-pkey="${esc(pKey)}"${!hasCode ? " disabled" : ""}>${uiIcon("check")}<span>Отправить решение</span></button>`;
      const nextBtnHtml = att.checked && att.ok && hasNext
        ? `<button type="button" class="btn soft" data-a="${esc(nextAction)}"><span>${esc(nextCardLabel)}</span>${uiIcon("arrow")}</button>`
        : "";

      const errHtml = att.runError ? `<div class="crs-code-err">${esc(att.runError)}</div>` : "";
      const resList = Array.isArray(att.results) ? att.results : [];
      const resHtml = resList.length
        ? `<div class="crs-code-results">${resList.map((r) => {
          const rBadge = r.passed ? "Пройден" : (r.error ? "Ошибка" : "Неверный ответ");
          const details = r.hidden
            ? `<span class="small muted">Скрытый тест</span>`
            : `<span class="small muted">${r.error ? esc(r.error) : `Ожидалось: <code>${esc(r.expected || "")}</code> · Получено: <code>${esc(r.actual || "пусто")}</code>`}</span>`;
          return `<div class="crs-code-res-row ${r.passed ? "ok" : "bad"}">
            <span class="tabular-nums"><b>Тест ${r.index}</b> · ${rBadge} (${r.timeMs} мс)</span>
            ${details}
          </div>`;
        }).join("")}</div>`
        : "";

      let fbHtml = "";
      if (att.checked) {
        if (langObj.runnable) {
          const passedCnt = resList.filter((r) => r.passed).length;
          const totalCnt = tests.length || resList.length;
          const fbTitle = att.ok
            ? `Все тесты пройдены (${passedCnt}/${totalCnt})`
            : `Пройдено тестов: ${passedCnt} из ${totalCnt}`;
          fbHtml = `<div class="feedback" data-r="${att.ok ? "2" : "0"}">
            <div class="fb-title">${uiIcon(att.ok ? "check" : "alert")}<span>${fbTitle}</span></div>
            ${step.explain ? `<p class="small">${esc(step.explain)}</p>` : ""}
          </div>`;
        } else {
          fbHtml = `<div class="feedback" data-r="2">
            <div class="fb-title">${uiIcon("check")}<span>Решение отправлено на проверку преподавателю</span></div>
            ${step.explain ? `<p class="small">${esc(step.explain)}</p>` : ""}
          </div>`;
        }
      }

      return `<article class="card pad-lg crs-step-card">
        ${att.checked && att.ok ? `<div class="crs-step-head"><span class="crs-done-chip">${uiIcon("check")}<span>Пройдено</span></span></div>` : ""}
        <h3 class="crs-step-title">${esc(step.title || "Задача с кодом")}</h3>
        ${rawBody ? `<div class="qtext">${renderMarkdownBodyHTML(rawBody)}</div>` : ""}
        ${exHtml}
        ${ideHtml}
        <div class="crs-step-actions">${primaryActHtml}${nextBtnHtml}</div>
        ${errHtml}
        ${resHtml}
        ${fbHtml}
      </article>`;
    }

    const qt = step.qtype || "single";
    const existingAtt = state.previewAttempts[pKey];
    const needFresh = !existingAtt
      || (qt === "multi" && !Array.isArray(existingAtt.picks))
      || (qt === "single" && existingAtt.pick === undefined)
      || (qt === "input" && existingAtt.input === undefined)
      || (qt === "match" && !Array.isArray(existingAtt.pairs))
      || (qt === "order" && !Array.isArray(existingAtt.order))
      || (qt === "gaps" && !Array.isArray(existingAtt.gaps))
      || (qt === "punct" && !Array.isArray(existingAtt.digits))
      || (qt === "classify" && !Array.isArray(existingAtt.cats));
    if (needFresh) {
      state.previewAttempts[pKey] = initPreviewAttempt(step);
    }
    const att = state.previewAttempts[pKey];
    let bodyHTML = "";

    if (qt === "single" || qt === "multi") {
      const options = Array.isArray(step.options) ? step.options : [];
      const expSet = new Set(Array.isArray(step.answer) ? step.answer.map(Number) : [Number(step.answer)]);
      const pickedSet = new Set(qt === "multi" ? (att.picks || []) : (Number.isInteger(att.pick) ? [att.pick] : []));
      bodyHTML = `<div class="opts">
        ${options.map((optText, oi) => {
          const isPick = pickedSet.has(oi);
          const isRight = expSet.has(oi);
          let cls = "opt";
          let mark = "";
          if (att.checked) {
            if (isPick && isRight) { cls += " ok"; mark = `<span class="opt-mark">Верно</span>`; }
            else if (isPick && !isRight) { cls += " bad"; mark = `<span class="opt-mark">Ошибка</span>`; }
            else if (!isPick && isRight) { cls += " miss"; mark = `<span class="opt-mark">Верный вариант</span>`; }
          }
          return `<button type="button" class="${cls}" data-a="ta-prev-pick" data-pkey="${esc(pKey)}" data-idx="${oi}" aria-pressed="${isPick ? "true" : "false"}"${att.checked ? " disabled" : ""}>
            <span class="opt-key">${oi + 1}</span>
            <span>${esc(optText || `Вариант ${oi + 1}`)}</span>
            ${mark}
          </button>`;
        }).join("")}
      </div>`;
    } else if (qt === "input") {
      bodyHTML = `<div class="crs-input-wrap">
        <input class="answer-input" data-ta-input="prevInput" data-pkey="${esc(pKey)}" value="${esc(att.input || "")}" placeholder="${esc(step.placeholder || "Введите ответ...")}"${att.checked ? " disabled" : ""}>
      </div>`;
    } else if (qt === "match") {
      const leftList = Array.isArray(step.l) ? step.l : [];
      const rightList = Array.isArray(step.r) ? step.r : [];
      const expAns = Array.isArray(step.answer) ? step.answer : [];
      const legend = `<div class="legend-r long">${rightList.map((rTxt, rIdx) => `<div><b>${rIdx + 1})</b>${esc(rTxt)}</div>`).join("")}</div>`;
      const rows = `<div class="mrows">${leftList.map((lTxt, lIdx) => {
        const curVal = Array.isArray(att.pairs) ? att.pairs[lIdx] : -1;
        const rowRight = att.checked && curVal === Number(expAns[lIdx]);
        const cls = att.checked ? (rowRight ? "mrow ok" : "mrow bad") : "mrow";
        const btns = rightList.map((_, rIdx) => `<button type="button" data-a="ta-prev-match" data-pkey="${esc(pKey)}" data-row="${lIdx}" data-val="${rIdx}" aria-pressed="${curVal === rIdx ? "true" : "false"}"${att.checked ? " disabled" : ""}>${rIdx + 1}</button>`).join("");
        const fix = att.checked && !rowRight && Number.isInteger(expAns[lIdx])
          ? `<div class="mrow-fix">Верно: <b>${expAns[lIdx] + 1})</b> ${esc(rightList[expAns[lIdx]] || "")}</div>`
          : "";
        return `<div class="${cls}"><div>${esc(lTxt)}</div><div class="seg" role="group">${btns}</div>${fix}</div>`;
      }).join("")}</div>`;
      bodyHTML = `${legend}${rows}`;
    } else if (qt === "order") {
      const items = Array.isArray(step.o) ? step.o : [];
      const exp = Array.isArray(step.answer) ? step.answer : [];
      const pickedOrder = Array.isArray(att.order) ? att.order : [];
      bodyHTML = `<div class="order-pool">
        ${items.map((txt, idx) => {
          const pos = pickedOrder.indexOf(idx);
          let cls = "ord";
          if (att.checked) cls += exp[pos] === idx ? " ok" : " bad";
          return `<button type="button" class="${cls}" data-a="ta-prev-order" data-pkey="${esc(pKey)}" data-idx="${idx}"${att.checked ? " disabled" : ""}>
            <span class="opt-key tabular-nums">${pos >= 0 ? (pos + 1) : "·"}</span>
            <span>${esc(txt)}</span>
          </button>`;
        }).join("")}
      </div>
      ${pickedOrder.length && !att.checked ? `<div><button type="button" class="btn sm" data-a="ta-prev-order-clear" data-pkey="${esc(pKey)}">Сбросить</button></div>` : ""}`;
    } else if (qt === "gaps") {
      const parts = String(step.text || "").split(/(\{\{\d+\}\})/g);
      const exp = Array.isArray(step.answer) ? step.answer : [];
      const normGap = (v) => String(v == null ? "" : v).trim().toLowerCase().replace(/\s+/g, "");
      const renderedText = parts.map((chunk) => {
        const m = /^\{\{(\d+)\}\}$/.exec(chunk);
        if (!m) return esc(chunk);
        const sIdx = Number(m[1]);
        const filled = String((att.gaps && att.gaps[sIdx]) || "");
        const active = !att.checked && att.activeSlot === sIdx;
        let cls = "crs-gap-slot";
        if (active) cls += " is-active";
        if (filled) cls += " is-filled";
        if (att.checked) cls += normGap(filled) === normGap(exp[sIdx]) ? " ok" : " bad";
        return `<button type="button" class="${cls}" data-a="ta-prev-gap-slot" data-pkey="${esc(pKey)}" data-slot="${sIdx}"${att.checked ? " disabled" : ""}>${esc(filled || `${sIdx + 1}?`)}</button>`;
      }).join("");
      const bank = `<div class="crs-gap-bank" role="group" aria-label="Варианты для подстановки">${(step.bank || []).map((val) => `<button type="button" class="crs-gap-chip" data-a="ta-prev-gap-chip" data-pkey="${esc(pKey)}" data-val="${esc(val)}"${att.checked ? " disabled" : ""}>${esc(val)}</button>`).join("")}</div>`;
      const expLine = att.checked && !att.ok
        ? `<div class="small muted">Верные вставки: <b>${exp.map((v, i) => `${i + 1}) ${esc(v)}`).join(" · ")}</b></div>`
        : "";
      bodyHTML = `<div class="crs-gaps-text">${renderedText}</div>${bank}${expLine}`;
    } else if (qt === "punct") {
      const parts = String(step.text || "").split(/(\{\{\d+\}\})/g);
      const picked = new Set((att.digits || []).map(Number));
      const exp = new Set((step.answer || []).map(Number));
      const renderedText = parts.map((chunk) => {
        const m = /^\{\{(\d+)\}\}$/.exec(chunk);
        if (!m) return esc(chunk);
        const num = Number(m[1]);
        const isOn = picked.has(num);
        const isRight = exp.has(num);
        let cls = "crs-punct-pin";
        if (att.checked) {
          if (isOn && isRight) cls += " ok";
          else if (isOn && !isRight) cls += " bad";
          else if (!isOn && isRight) cls += " miss";
        }
        return `<button type="button" class="${cls}" data-a="ta-prev-punct" data-pkey="${esc(pKey)}" data-num="${num}" aria-pressed="${isOn ? "true" : "false"}"${att.checked ? " disabled" : ""}>(${num})${isOn ? "," : ""}</button>`;
      }).join("");
      const sortedDigits = Array.from(picked).sort((a, b) => a - b);
      const preview = `<div class="crs-code-preview tabular-nums"><span>Запятые на месте цифр:</span> <b>${sortedDigits.length ? sortedDigits.join(", ") : "не выбрано"}</b></div>`;
      bodyHTML = `<div class="crs-punct-text">${renderedText}</div>${preview}`;
    } else if (qt === "classify") {
      const cats = Array.isArray(step.cats) && step.cats.length >= 2 ? step.cats : ["Верно", "Неверно"];
      const rows = Array.isArray(step.rows) ? step.rows : [];
      bodyHTML = `<div class="crs-classify-list">
        ${rows.map((r, rIdx) => {
          const curCat = Array.isArray(att.cats) ? att.cats[rIdx] : -1;
          const rowRight = att.checked && curCat === Number(r.answer);
          const cls = att.checked ? (rowRight ? "crs-classify-row ok" : "crs-classify-row bad") : "crs-classify-row";
          return `<div class="${cls}">
            <div class="crs-classify-text">${esc(r.text || "")}</div>
            <div class="crs-classify-btns" role="group">
              ${cats.slice(0, 2).map((cName, cIdx) => `<button type="button" class="crs-classify-btn" data-a="ta-prev-classify" data-pkey="${esc(pKey)}" data-row="${rIdx}" data-val="${cIdx}" aria-pressed="${curCat === cIdx ? "true" : "false"}"${att.checked ? " disabled" : ""}>${esc(cName)}</button>`).join("")}
            </div>
          </div>`;
        }).join("")}
      </div>`;
    }

    const ready = isPreviewReady(step, att);
    const fbHtml = att.checked
      ? `<div class="feedback" data-r="${att.ok ? "2" : "0"}">
          <div class="fb-title">${uiIcon(att.ok ? "check" : "alert")}<span>${att.ok ? "Верно! Шаг засчитан" : "Есть ошибка — разберём правило"}</span></div>
          ${step.explain ? `<p class="small">${esc(step.explain)}</p>` : ""}
        </div>`
      : "";
    const btnsHtml = !att.checked
      ? `<button type="button" class="btn primary" data-a="ta-prev-check" data-pkey="${esc(pKey)}"${ready ? "" : " disabled"}>${uiIcon("check")}<span>Проверить ответ</span></button>`
      : `${hasNext && att.ok ? `<button type="button" class="btn primary" data-a="${esc(nextAction)}"><span>${esc(nextCardLabel)}</span>${uiIcon("arrow")}</button>` : ""}
         <button type="button" class="btn${att.ok ? "" : " primary"}" data-a="ta-prev-reset" data-pkey="${esc(pKey)}">${uiIcon("repeat")}<span>${att.ok ? "Решить ещё раз" : "Попробовать снова"}</span></button>`;

    return `<article class="card pad-lg crs-step-card">
      ${att.checked && att.ok ? `<div class="crs-step-head"><span class="crs-done-chip">${uiIcon("check")}<span>Пройдено</span></span></div>` : ""}
      <h3 class="crs-step-title">${esc(step.title || "Проверка")}</h3>
      ${step.prompt ? (String(step.prompt).includes("\n") || String(step.prompt).includes("|") ? `<div class="qtext">${renderMarkdownBodyHTML(step.prompt)}</div>` : `<p class="qtext">${formatRichTextHTML(step.prompt)}</p>`) : ""}
      <div class="small muted">${esc(quizPromptHintRu(step))}</div>
      ${bodyHTML}
      ${fbHtml}
      <div class="crs-step-actions">${btnsHtml}</div>
    </article>`;
  }

  function parseGapsTemplate(rawText, rawDistractors) {
    let idx = 0;
    const answer = [];
    const text = String(rawText || "").replace(/\[([^\[\]\n]+)\]/g, (full, inner) => {
      const ans = String(inner || "").trim();
      if (!ans) return full;
      answer.push(ans);
      return `{{${idx++}}}`;
    });
    const distractors = String(rawDistractors || "")
      .split(/[,;\n]+/)
      .map((x) => x.trim())
      .filter(Boolean);
    const bank = [];
    const seen = new Set();
    answer.concat(distractors).forEach((item) => {
      const key = item.toLowerCase();
      if (!item || seen.has(key)) return;
      seen.add(key);
      bank.push(item);
    });
    return { text, answer, bank, distractors };
  }

  function extractGapsTemplate(step) {
    const ans = Array.isArray(step && step.answer) ? step.answer : [];
    const gapsText = String((step && step.text) || "").replace(/\{\{(\d+)\}\}/g, (_, n) => {
      const v = ans[Number(n)];
      return `[${v != null ? String(v) : ""}]`;
    });
    const ansSet = new Set(ans.map((x) => String(x || "").trim().toLowerCase()).filter(Boolean));
    const bank = Array.isArray(step && step.bank) ? step.bank : [];
    const dist = [];
    const seen = new Set();
    bank.forEach((b) => {
      const s = String(b || "").trim();
      const k = s.toLowerCase();
      if (s && !ansSet.has(k) && !seen.has(k)) {
        seen.add(k);
        dist.push(s);
      }
    });
    return { gapsText, gapsDistractors: dist.join(", ") };
  }

  function renderGapsPreviewSummaryHTML(rawText, rawDistractors) {
    const p = parseGapsTemplate(rawText, rawDistractors);
    if (!p.answer.length) {
      return `<div class="small muted">Заключите нужные буквы или слова в квадратные скобки, например: <code>з[а]рница</code> — пропуски и банк вариантов появятся автоматически.</div>`;
    }
    return `<div class="small muted">Найдено пропусков: <b>${p.answer.length}</b> · ${p.answer.map((v, i) => `<span><b>${i + 1})</b> ${esc(v)}</span>`).join(" · ")}</div>
      <div class="cb-gaps-preview-row">
        <span class="small muted">Банк:</span>
        ${p.bank.map((v) => `<span class="crs-gap-chip">${esc(v)}</span>`).join("")}
      </div>`;
  }

  function parsePunctTemplate(rawText, rawAnswer) {
    const digitSet = new Set();
    const text = String(rawText || "").replace(/(?:\{\{(\d+)\}\}|\((\d+)\))/g, (full, a, b) => {
      const num = Number(a || b);
      if (!Number.isInteger(num) || num <= 0) return full;
      digitSet.add(num);
      return `{{${num}}}`;
    });
    const digits = Array.from(digitSet).sort((a, b) => a - b);
    const answer = Array.from(new Set((Array.isArray(rawAnswer) ? rawAnswer : [])
      .map(Number)
      .filter((n) => Number.isInteger(n) && digitSet.has(n)))).sort((a, b) => a - b);
    return {
      text,
      digits,
      answer,
      allowEmpty: digits.length > 0 && answer.length === 0
    };
  }

  function extractPunctTemplate(step) {
    const punctText = String((step && step.text) || "").replace(/\{\{(\d+)\}\}/g, "($1)");
    const punctAnswer = Array.from(new Set((Array.isArray(step && step.answer) ? step.answer : [])
      .map(Number)
      .filter((n) => Number.isInteger(n) && n > 0))).sort((a, b) => a - b);
    return { punctText, punctAnswer };
  }

  function renderPunctDigitsPickerHTML(rawText, rawAnswer) {
    const p = parsePunctTemplate(rawText, rawAnswer);
    if (!p.digits.length) {
      return `<span class="cb-label">Позиции для запятых</span>
        <div class="small muted">Расставьте в тексте позиции в круглых скобках: <code>(1)</code>, <code>(2)</code>, <code>(3)</code>… — ниже появятся кнопки выбора верных цифр.</div>`;
    }
    const ansSet = new Set(p.answer);
    return `<span class="cb-label">Отметьте позиции, где должна стоять запятая</span>
      <div class="cb-chip-row">
        ${p.digits.map((d) => {
          const isOn = ansSet.has(d);
          return `<button type="button" class="cb-pick-chip${isOn ? " is-on" : ""}" data-a="ta-step-punct-toggle" data-num="${d}" aria-pressed="${isOn ? "true" : "false"}">(${d})${isOn ? "," : ""}</button>`;
        }).join("")}
      </div>
      <div class="small muted tabular-nums">${p.answer.length ? `Верный ответ: <b>${p.answer.join(", ")}</b>` : "Если запятые не нужны ни на одной позиции, оставьте все цифры невыбранными."}</div>`;
  }

  function buildStepPayloadFromEditor() {
    const ns = state.newStep;
    const baseStep = ns.presetStep ? JSON.parse(JSON.stringify(ns.presetStep)) : {};
    const stepId = (state.editingStepIdx >= 0 && ns.editingId) ? ns.editingId : ("step-" + Date.now());
    const moduleIdVal = String(ns.moduleId || "").trim() || (baseStep.moduleId || undefined);
    const topicIdVal = String(ns.topicId || "").trim() || (baseStep.topicId || undefined);
    const moduleVal = (ns.module !== undefined && ns.module !== null) ? String(ns.module).trim() : (baseStep.module || "");
    const moduleSubVal = String(ns.moduleSubtitle || "").trim() || (baseStep.moduleSubtitle || undefined);
    const topicCodeVal = String(ns.topicCode || "").trim() || (baseStep.topicCode || undefined);
    const topicTitleVal = (ns.topicTitle !== undefined && ns.topicTitle !== null) ? String(ns.topicTitle).trim() : (baseStep.topicTitle || "");
    const titleVal = String(ns.title || "").trim();

    const meta = {};
    if (moduleIdVal) {
      meta.moduleId = moduleIdVal;
      meta.module = moduleVal;
    } else if (moduleVal) {
      meta.module = moduleVal;
    }
    if (moduleSubVal) meta.moduleSubtitle = moduleSubVal;
    if (topicIdVal) {
      meta.topicId = topicIdVal;
      meta.topicTitle = topicTitleVal;
    } else if (topicTitleVal) {
      meta.topicTitle = topicTitleVal;
    }
    if (topicCodeVal) meta.topicCode = topicCodeVal;
    const moduleHiddenVal = ns.moduleHidden !== undefined ? Boolean(ns.moduleHidden) : Boolean(baseStep.moduleHidden);
    const topicHiddenVal = ns.topicHidden !== undefined ? Boolean(ns.topicHidden) : Boolean(baseStep.topicHidden);
    if (moduleHiddenVal) meta.moduleHidden = true; else delete baseStep.moduleHidden;
    if (topicHiddenVal) meta.topicHidden = true; else delete baseStep.topicHidden;

    if (ns.kind === "theory") {
      const blocks = [];
      const rawBody = String(ns.body || "").replace(/^\n+|\n+$/g, "");
      if (rawBody.trim()) {
        blocks.push({ type: "p", text: rawBody });
      }
      const bullets = ns.bulletsEnabled
        ? (Array.isArray(ns.bullets) ? ns.bullets : []).map((x) => String(x || "").trim()).filter(Boolean)
        : [];
      if (bullets.length) blocks.push({ type: "list", items: bullets });
      if (Array.isArray(ns.extraBlocks) && ns.extraBlocks.length) {
        ns.extraBlocks.forEach((eb) => { if (eb) blocks.push(eb); });
      }
      const coText = String(ns.calloutText || "").trim();
      const coTitle = String(ns.calloutTitle || "Запомните сразу").trim() || "Запомните сразу";
      if (ns.calloutEnabled && coText) {
        blocks.push({
          type: "callout",
          tone: ns.calloutTone === "warn" ? "warn" : "accent",
          title: coTitle,
          text: coText
        });
      }
      return Object.assign({
        id: stepId,
        kind: "theory",
        badge: String(ns.badge || "").trim() || "Теория · Блок 1",
        title: titleVal,
        videoUrl: ns.videoEnabled ? (String(ns.videoUrl || "").trim() || undefined) : undefined,
        blocks,
        contentMd: rawBody || undefined
      }, meta);
    }
    if (ns.kind === "homework") {
      const cleanHwFiles = (Array.isArray(ns.hwFiles) ? ns.hwFiles : [])
        .filter((f) => f && f.url)
        .map((f) => ({
          url: String(f.url || ""),
          name: String(f.name || "Файл"),
          ext: String(f.ext || ""),
          sizeBytes: Number(f.sizeBytes || 0),
          sizeLabel: String(f.sizeLabel || "")
        }));
      return Object.assign({
        id: stepId,
        kind: "homework",
        badge: String(ns.badge || "").trim() || "Задание",
        title: titleVal,
        deadline: normalizeDeadlineDateIso(ns.deadline) || undefined,
        deliverableFormat: "Любой файл",
        checkMode: ns.checkMode === "auto" ? "auto" : "manual",
        files: cleanHwFiles.length ? cleanHwFiles : undefined,
        rubricText: String(ns.rubricText || "").trim() || undefined,
        contentMd: String(ns.body || "").trim() || undefined
      }, meta);
    }
    if (ns.kind === "code") {
      const tests = (Array.isArray(ns.tests) ? ns.tests : [])
        .map((t) => ({
          stdin: String((t && t.stdin) || "").replace(/\r\n/g, "\n"),
          expected: String((t && t.expected) || "").replace(/\r\n/g, "\n").trimEnd(),
          hidden: !!(t && t.hidden)
        }))
        .filter((t) => t.stdin.trim() || t.expected.trim());
      const langObj = getCodeLangObj(ns.lang);
      const starterRaw = String(ns.starterCode || "");
      const solRaw = String(ns.solutionCode || "");
      return Object.assign({
        id: stepId,
        kind: "code",
        qtype: "code",
        lang: langObj.id,
        badge: `Код · ${langObj.label}`,
        title: titleVal,
        prompt: String(ns.prompt || "").trim() || undefined,
        starterCode: starterRaw.trim() ? starterRaw : undefined,
        solutionCode: (ns.solutionEnabled && solRaw.trim()) ? solRaw : undefined,
        tests,
        explain: ns.explainEnabled ? (String(ns.explain || "").trim() || undefined) : undefined
      }, meta);
    }

    const qt = ns.qtype || "single";
    const stepKind = ns.kind === "test" ? "test" : "practice";
    const out = Object.assign(baseStep, meta, {
      id: stepId,
      kind: stepKind,
      qtype: qt,
      badge: String(ns.badge || "").trim() || quizFormatLabel(qt),
      title: titleVal,
      prompt: String(ns.prompt || "").trim() || undefined,
      explain: String(ns.explain || "").trim() || undefined
    });

    if (qt === "single" || qt === "multi") {
      const cleanOpts = (Array.isArray(ns.options) ? ns.options : []).map((x) => String(x || "").trim()).filter(Boolean);
      const idxs = (Array.isArray(ns.correctIndices) ? ns.correctIndices : [0])
        .filter((n) => Number.isInteger(n) && n >= 0 && (!cleanOpts.length || n < cleanOpts.length));
      const effectiveQt = idxs.length > 1 ? "multi" : "single";
      out.qtype = effectiveQt;
      out.badge = String(ns.badge || "").trim() || quizFormatLabel(effectiveQt);
      out.options = cleanOpts;
      out.answer = effectiveQt === "multi" ? idxs : (idxs.length ? idxs[0] : 0);
    } else if (qt === "input") {
      const parts = String(ns.answer || "").split(/\s*;\s*/).map((x) => x.trim()).filter(Boolean);
      out.answer = parts.length > 1 ? parts : (parts[0] || "");
    } else if (qt === "match") {
      const m = compileMatchData(ns.pairs);
      out.l = m.l;
      out.r = m.r;
      out.answer = m.answer;
      out.pairs = m.pairs;
    } else if (qt === "order") {
      const ord = compileOrderData(ns.orderItems);
      out.o = ord.o;
      out.answer = ord.answer;
      out.orderCorrect = ord.orderCorrect;
    } else if (qt === "classify") {
      const cats = [
        String((ns.classifyCats && ns.classifyCats[0]) || "Верно").trim() || "Верно",
        String((ns.classifyCats && ns.classifyCats[1]) || "Неверно").trim() || "Неверно"
      ];
      const rows = (Array.isArray(ns.classifyRows) ? ns.classifyRows : [])
        .map((r) => ({ text: String((r && r.text) || "").trim(), answer: Number(r && r.answer) === 1 ? 1 : 0 }))
        .filter((r) => r.text);
      out.cats = cats;
      out.rows = rows;
    } else if (qt === "gaps") {
      const g = parseGapsTemplate(ns.gapsText, ns.gapsDistractors);
      out.text = g.text;
      out.answer = g.answer;
      out.bank = g.bank;
    } else if (qt === "punct") {
      const p = parsePunctTemplate(ns.punctText, ns.punctAnswer);
      out.text = p.text;
      out.answer = p.answer;
      if (p.allowEmpty) out.allowEmpty = true;
    }
    return out;
  }

  function loadStepIntoEditor(step, idx, opts) {
    const base = defaultNewStep();
    const lk = stepLogicalKind(step);
    const qt = (step && step.qtype) || "single";
    const blocks = Array.isArray(step && step.blocks) ? step.blocks : [];
    const pBlocks = blocks.filter((b) => b && b.type === "p").map((b) => String(b.text || "")).filter((t) => t.trim().length > 0);
    const listBlocks = blocks.filter((b) => b && b.type === "list" && Array.isArray(b.items));
    const listItems = listBlocks.reduce((acc, b) => acc.concat(b.items.map((x) => String(x || ""))), []);
    const calloutBlk = blocks.find((b) => b && b.type === "callout") || null;
    const extraBlks = blocks.filter((b) => b && b.type !== "p" && b.type !== "list" && b.type !== "callout");
    const bodyText = pBlocks.length ? pBlocks.join("\n\n") : String((step && step.contentMd) || "");
    const optsArr = Array.isArray(step && step.options) && step.options.length ? step.options.slice() : ["", "", ""];
    let correct = [0];
    if (Array.isArray(step && step.answer) && (qt === "multi" || qt === "single")) {
      correct = step.answer.map(Number).filter((n) => Number.isInteger(n) && n >= 0);
    } else if ((qt === "single" || qt === "multi") && Number.isInteger(Number(step && step.answer))) {
      correct = [Number(step.answer)];
    }
    const ansInput = qt === "input"
      ? (Array.isArray(step && step.answer) ? step.answer.join("; ") : String((step && step.answer) || ""))
      : "";
    const gapsData = qt === "gaps" ? extractGapsTemplate(step) : { gapsText: "", gapsDistractors: "" };
    const punctData = qt === "punct" ? extractPunctTemplate(step) : { punctText: "", punctAnswer: [] };
    state.editingStepIdx = Number.isInteger(idx) ? idx : -1;
    state.stepFormOpen = opts && opts.openLegacyForm !== undefined ? !!opts.openLegacyForm : true;
    state.newStep = Object.assign(base, {
      editingId: (step && step.id) || "",
      kind: lk,
      qtype: isQuizKind(lk) ? (QUIZ_FORMATS.some((f) => f.id === qt) ? qt : "single") : "single",
      moduleId: (step && step.moduleId) || "",
      module: (step && step.module) || "",
      moduleSubtitle: (step && step.moduleSubtitle) || "",
      moduleHidden: Boolean(step && step.moduleHidden),
      topicId: (step && step.topicId) || "",
      topicCode: (step && step.topicCode) || "",
      topicTitle: (step && step.topicTitle) || "",
      topicHidden: Boolean(step && step.topicHidden),
      badge: (step && step.badge) || "",
      title: (step && step.title) || "",
      body: bodyText || "",
      bullets: listItems.length ? listItems : [""],
      bulletsEnabled: listItems.some((x) => String(x || "").trim().length > 0),
      calloutEnabled: Boolean(calloutBlk && (String(calloutBlk.text || "").trim() || String(calloutBlk.title || "").trim())),
      calloutTone: (calloutBlk && calloutBlk.tone === "warn") ? "warn" : "accent",
      calloutTitle: (calloutBlk && calloutBlk.title) || "Запомните сразу",
      calloutText: (calloutBlk && calloutBlk.text) || "",
      videoEnabled: Boolean(String((step && step.videoUrl) || "").trim()),
      videoUrl: (step && step.videoUrl) || "",
      deadline: normalizeDeadlineDateIso(step && step.deadline),
      deliverableFormat: (step && step.deliverableFormat) || "Любой файл",
      rubricText: (step && step.rubricText) || "",
      checkMode: (step && step.checkMode === "auto") ? "auto" : "manual",
      hwFiles: Array.isArray(step && step.files) ? step.files.map((f) => Object.assign({}, f)) : [],
      hwUploading: false,
      hwUploadName: "",
      hwUploadPct: 0,
      hwUploadStats: "",
      prompt: (step && step.prompt) || "",
      options: optsArr,
      correctIndices: correct.length ? correct : [0],
      answer: ansInput,
      explain: (step && step.explain) || "",
      explainEnabled: Boolean(String((step && step.explain) || "").trim()),
      pairs: qt === "match" ? extractMatchPairs(step) : base.pairs,
      orderItems: qt === "order" ? extractOrderItems(step) : base.orderItems,
      classifyCats: (qt === "classify" && Array.isArray(step && step.cats) && step.cats.length >= 2) ? step.cats.slice(0, 2) : base.classifyCats,
      classifyRows: (qt === "classify" && Array.isArray(step && step.rows) && step.rows.length) ? step.rows.map((r) => ({ text: String(r.text || ""), answer: Number(r.answer) === 1 ? 1 : 0 })) : base.classifyRows,
      gapsText: gapsData.gapsText,
      gapsDistractors: gapsData.gapsDistractors,
      punctText: punctData.punctText,
      punctAnswer: punctData.punctAnswer,
      lang: (step && step.lang) || "python",
      starterCode: (step && step.starterCode) || "",
      solutionCode: (step && step.solutionCode) || "",
      solutionEnabled: Boolean(String((step && step.solutionCode) || "").trim()),
      tests: (Array.isArray(step && step.tests) && step.tests.length) ? step.tests.map((t) => ({ stdin: String(t.stdin || ""), expected: String(t.expected || ""), hidden: !!t.hidden })) : base.tests,
      extraBlocks: extraBlks,
      presetStep: step ? JSON.parse(JSON.stringify(step)) : null
    });
    state.codeEditorRun = null;
  }

  function getActiveStudioCourse() {
    if (state.courseFormOpen) {
      const nc = state.newCourse;
      if (!Array.isArray(nc.steps)) nc.steps = buildPresetSteps(nc.preset || "module", nc.title || "");
      return {
        id: "__draft__",
        isDraft: true,
        code: "",
        title: String(nc.title || "").trim() || "Новый курс",
        subject: String(nc.subject || "").trim(),
        description: String(nc.description || "").trim(),
        tone: nc.tone || "blue",
        groups: nc.accessMode === "groups" ? (Array.isArray(nc.groups) ? nc.groups : []) : [],
        isPublished: nc.isPublished !== false,
        templateSteps: nc.steps
      };
    }
    const courses = getAllCatalogCourses();
    return state.courseOpenId ? (courses.find((c) => c.id === state.courseOpenId) || null) : null;
  }

  async function commitCourseSteps(courseObj, nextSteps, toastMsg) {
    if (!courseObj) return;
    const cleanSteps = Array.isArray(nextSteps) ? nextSteps : [];
    if (courseObj.isDraft || courseObj.id === "__draft__") {
      state.newCourse.steps = cleanSteps;
      if (toastMsg) notify(toastMsg);
      renderApp();
      return;
    }
    courseObj.templateSteps = cleanSteps;
    renderApp();
    try {
      await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(courseObj.id)}/steps`, {
        method: "PUT",
        body: JSON.stringify({ steps: cleanSteps })
      });
      await refreshState();
      if (toastMsg) notify(toastMsg);
    } catch (e) { notify(e.message); }
  }

  function createEmptyStepForKind(kind, meta, qtype) {
    const uid = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    const base = {
      id: `st-${kind}-${uid}`,
      moduleId: (meta && meta.moduleId) || "",
      module: (meta && meta.module !== undefined) ? String(meta.module) : ((meta && meta.moduleId) ? "" : "Основы курса"),
      moduleSubtitle: (meta && meta.moduleSubtitle) || "",
      topicId: (meta && meta.topicId) || "",
      topicCode: (meta && meta.topicCode) || "№1",
      topicTitle: (meta && meta.topicTitle !== undefined) ? String(meta.topicTitle) : ""
    };
    if (meta && meta.moduleHidden) base.moduleHidden = true;
    if (meta && meta.topicHidden) base.topicHidden = true;
    if (kind === "practice" || kind === "test") {
      const rawQt = qtype || (meta && meta.qtype) || "single";
      const qt = QUIZ_FORMATS.some((f) => f.id === rawQt) ? rawQt : "single";
      const out = Object.assign(base, {
        kind: kind === "practice" ? "practice" : "test",
        qtype: qt,
        badge: quizFormatLabel(qt),
        title: "",
        prompt: "",
        explain: ""
      });
      if (qt === "multi") {
        out.options = ["", "", ""];
        out.answer = [0];
      } else if (qt === "input") {
        out.answer = "";
      } else if (qt === "match") {
        out.pairs = [{ l: "", r: "" }, { l: "", r: "" }];
        out.l = [];
        out.r = [];
        out.answer = [];
      } else if (qt === "order") {
        out.orderItems = ["", "", ""];
        out.o = [];
        out.answer = [];
        out.orderCorrect = [];
      } else if (qt === "classify") {
        out.cats = ["Верно", "Неверно"];
        out.rows = [{ text: "", answer: 0 }, { text: "", answer: 1 }];
      } else if (qt === "gaps") {
        out.text = "";
        out.bank = [];
        out.answer = [];
      } else if (qt === "punct") {
        out.text = "";
        out.answer = [];
      } else {
        out.options = ["", "", ""];
        out.answer = 0;
      }
      return out;
    }
    if (kind === "code") {
      return Object.assign(base, {
        kind: "code",
        qtype: "code",
        lang: "python",
        badge: "Код · Python",
        title: "",
        prompt: "",
        starterCode: "",
        tests: [{ stdin: "", expected: "", hidden: false }]
      });
    }
    if (kind === "homework") {
      return Object.assign(base, {
        kind: "homework",
        badge: "Задание",
        title: "",
        deliverableFormat: "Любой файл",
        checkMode: "manual",
        files: [],
        contentMd: ""
      });
    }
    return Object.assign(base, {
      kind: "theory",
      badge: "Теория · Блок 1",
      title: "",
      blocks: [],
      contentMd: ""
    });
  }

  function syncStepEditorForTopicStep(topic, stepIdx) {
    if (!topic || !Array.isArray(topic.steps) || !topic.steps.length) {
      state.editingStepIdx = -1;
      state.newStep = defaultNewStep();
      return;
    }
    const safeIdx = Math.max(0, Math.min(topic.steps.length - 1, Number(stepIdx) || 0));
    state.courseStepIdx = safeIdx;
    if (!isCourseEditable(getActiveStudioCourse())) return;
    const ref = topic.steps[safeIdx];
    loadStepIntoEditor(ref.step, ref.flatIdx, { openLegacyForm: false });
    state.topicTitleDraft = topic.title || "";
    state.topicCodeDraft = topic.code || "";
  }

  function renderCourseIdentityFieldsHTML(draft, mode) {
    const isCreate = mode === "create";
    const pref = isCreate ? "nc" : "ec";
    const actPref = isCreate ? "ta-nc" : "ta-ec";
    const allGroups = knownGroupsList();
    const selGroups = Array.isArray(draft.groups) ? draft.groups : [];
    const customGroups = selGroups.filter((g) => !allGroups.includes(displayGroupName(g)));
    const chips = allGroups.concat(customGroups);
    const showGroupPicker = !isCreate || draft.accessMode === "groups";

    return `${isCreate ? `<div class="cb-field">
        <span class="cb-label">Стартовая структура модулей и тем</span>
        <div class="cb-preset-grid">
          ${COURSE_PRESETS.map((p) => `<button type="button" class="cb-preset-card${draft.preset === p.id ? " is-active" : ""}" data-a="ta-nc-preset" data-preset="${esc(p.id)}">
            <b>${esc(p.title)}</b>
            <span>${esc(p.desc)}</span>
          </button>`).join("")}
        </div>
      </div>` : ""}
      <fieldset class="stu-notch-field">
        <legend><label for="cb-${pref}-title">Название курса</label></legend>
        <input class="stu-notch-input" id="cb-${pref}-title" data-ta-input="${pref}Title" value="${esc(draft.title || "")}" placeholder="Например: Основы Python, Английский B1 или Базы данных" required>
      </fieldset>
      <fieldset class="stu-notch-field is-select">
        <legend>Категория / ВУЗ (опционально)</legend>
        ${renderSdoCascadingPickerHTML({
          idPrefix: "cb-sdo-form",
          courses: state.data.courses || [],
          selectedPath: normalizeSdoCategoryPath(draft.categoryPath || ""),
          isOpen: !!state.sdoFormMenuOpen,
          browsePath: state.sdoFormBrowsePath,
          slideDir: state.sdoFormSlideDir,
          toggleAct: "ta-sdo-form-menu-toggle",
          enterAct: "ta-sdo-form-menu-enter",
          backAct: "ta-sdo-form-menu-back",
          selectAct: "ta-sdo-form-select",
          emptyTitle: "Выбрать категорию",
          emptySub: "Без привязки",
          footerLabel: "Без привязки (Общие дисциплины)",
          allowAllInBranch: true,
          allowCourseLeaves: false,
          fullWidth: true,
          triggerAriaLabel: "Выбрать категорию курса СДО СВФУ"
        })}
      </fieldset>
      <fieldset class="stu-notch-field">
        <legend><label for="cb-${pref}-subject">Направление</label></legend>
        <input class="stu-notch-input" id="cb-${pref}-subject" data-ta-input="${pref}Subject" value="${esc(draft.subject || "")}" placeholder="Например: Математика, Анализ данных, Вокал, Python…">
      </fieldset>
      <fieldset class="stu-notch-field is-textarea">
        <legend><label for="cb-${pref}-desc">Краткое описание</label></legend>
        <textarea class="stu-notch-textarea" id="cb-${pref}-desc" data-ta-input="${pref}Desc" rows="3" placeholder="Чему научатся ученики и в каком формате проходят занятия">${esc(draft.description || "")}</textarea>
      </fieldset>
      <div class="cb-field">
        <span class="cb-label">Цвет обложки</span>
        <div class="cb-swatch-row">
          ${COURSE_TONES.map((t) => `<button type="button" class="cb-swatch ${t.cls}${draft.tone === t.id ? " is-active" : ""}" data-a="${actPref}-tone" data-tone="${esc(t.id)}" aria-label="${esc(t.label)}" aria-pressed="${draft.tone === t.id ? "true" : "false"}"></button>`).join("")}
        </div>
      </div>
      <div class="cb-field">
        ${isCreate ? `<span class="cb-label">Кому открыть доступ</span>
        <div class="hh-seg equal" role="group" aria-label="Формат доступа к курсу">
          <button type="button" data-a="ta-nc-access" data-mode="invite" aria-pressed="${draft.accessMode !== "groups" ? "true" : "false"}">По коду приглашения</button>
          <button type="button" data-a="ta-nc-access" data-mode="groups" aria-pressed="${draft.accessMode === "groups" ? "true" : "false"}">Учебным группам</button>
        </div>` : ""}
        ${showGroupPicker ? (() => {
          const isGrpOpen = state.groupPickerOpen === pref;
          const uniqueSel = [];
          const seenSel = new Set();
          selGroups.forEach((rawG) => {
            const disp = displayGroupName(rawG);
            if (disp && !seenSel.has(disp)) { seenSel.add(disp); uniqueSel.push(disp); }
          });
          const chevronSvg = '<svg viewBox="0 0 14 14" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 5.25 7 8.75l3.5-3.5"/></svg>';
          return `<fieldset class="stu-notch-field is-combo">
            <legend><label for="cb-${pref}-group-draft">Учебные группы</label></legend>
            <div class="cb-grp-combo${isGrpOpen ? " is-open" : ""}" data-cb-grp-combo="${pref}">
              <div class="cb-grp-box">
                ${uniqueSel.map((disp) => `<span class="cb-grp-tag"><span>${esc(disp)}</span><button type="button" class="cb-grp-tag-x" data-a="${actPref}-group-toggle" data-group="${esc(disp)}" aria-label="Убрать группу ${esc(disp)}">×</button></span>`).join("")}
                <input class="cb-grp-inp" id="cb-${pref}-group-draft" data-ta-input="${pref}GroupDraft" data-cb-grp-input="${pref}" value="${esc(draft.groupDraft || "")}" placeholder="${uniqueSel.length ? "Добавить ещё группу…" : "Найти или ввести группу, например З-Б-ИВТ-23"}" autocomplete="off" aria-autocomplete="list" aria-expanded="${isGrpOpen ? "true" : "false"}" aria-controls="cb-${pref}-group-menu">
                <button type="button" class="cb-grp-caret" data-a="${actPref}-group-menu-toggle" aria-label="Открыть список групп" aria-expanded="${isGrpOpen ? "true" : "false"}">${chevronSvg}</button>
              </div>
              <div class="cb-grp-menu" id="cb-${pref}-group-menu" role="listbox" aria-multiselectable="true"${isGrpOpen ? "" : " hidden"}>${renderGroupPickerMenuBodyHTML(pref, draft)}</div>
            </div>
          </fieldset>`;
        })() : `<span class="small muted">После создания курс автоматически получит уникальный код — ученики смогут подключиться по нему.</span>`}
      </div>
      <button type="button" class="cb-publish-toggle" data-a="${actPref}-publish-toggle" aria-pressed="${draft.isPublished ? "true" : "false"}">
        <span class="small"><b>${draft.isPublished ? "Курс опубликован" : "Курс в черновиках"}</b> · ${draft.isPublished ? "открыт ученикам для записи" : "скрыт от записи"}</span>
        <span class="cb-switch-track${draft.isPublished ? " is-on" : ""}"><span class="cb-switch-thumb"></span></span>
      </button>`;
  }

  function renderStepEditorToolbarHTML(ns) {
    if (!ns) return "";
    const isTheory = ns.kind === "theory";
    const isCode = ns.kind === "code";
    const pop = state.mdPopover || "";
    const srcMode = !!state.mdSourceMode;
    const MD_COLORS = TA.MD_COLORS;
    const MD_BGS = TA.MD_BGS;

    return `<div class="cb-md-toolbar-wrap">
      <div class="cb-md-toolbar" role="toolbar" aria-label="Форматирование и блоки шага">
        <div class="cb-md-group">
          <button type="button" class="cb-md-btn is-b" data-a="ta-md-fmt" data-fmt="bold" data-cb-tip="Жирный (⌘B)" aria-label="Жирный"><b>Ж</b></button>
          <button type="button" class="cb-md-btn is-i" data-a="ta-md-fmt" data-fmt="italic" data-cb-tip="Курсив (⌘I)" aria-label="Курсив"><i>К</i></button>
          <button type="button" class="cb-md-btn is-u" data-a="ta-md-fmt" data-fmt="underline" data-cb-tip="Подчёркнутый (⌘U)" aria-label="Подчёркнутый"><u>Ч</u></button>
          <button type="button" class="cb-md-btn is-s" data-a="ta-md-fmt" data-fmt="strike" data-cb-tip="Зачёркнутый" aria-label="Зачёркнутый"><s>S</s></button>
          <span class="cb-md-sep" aria-hidden="true"></span>
          <button type="button" class="cb-md-btn cb-md-color-btn${pop === "color" ? " is-on" : ""}" data-a="ta-md-popover" data-pop="color" aria-expanded="${pop === "color" ? "true" : "false"}" data-cb-tip="Цвет текста" aria-label="Цвет текста"><span class="cb-md-letter-bar">A</span></button>
          <button type="button" class="cb-md-btn cb-md-bg-btn${pop === "bg" ? " is-on" : ""}" data-a="ta-md-popover" data-pop="bg" aria-expanded="${pop === "bg" ? "true" : "false"}" data-cb-tip="Выделить маркером" aria-label="Выделить маркером"><span class="cb-md-hl-bar">${uiIcon("highlighter")}</span></button>
          <span class="cb-md-sep" aria-hidden="true"></span>
          <button type="button" class="cb-md-btn" data-a="ta-md-fmt" data-fmt="code" data-cb-tip="Код (в строке или блок \`\`\`)" aria-label="Код">${uiIcon("code")}</button>
          <button type="button" class="cb-md-btn" data-a="ta-md-fmt" data-fmt="table" data-cb-tip="Вставить таблицу" aria-label="Таблица">${uiIcon("table")}</button>
          <label class="cb-md-btn cb-md-img-btn" data-cb-tip="Вставить фото" aria-label="Вставить фото">${uiIcon("image")}<input type="file" id="cb-md-img-file" data-cb-img-upload="1" accept="image/png,image/jpeg,image/webp,image/gif" multiple hidden></label>
          <label class="cb-md-btn cb-md-file-btn" data-cb-tip="Прикрепить файл (PDF, DOCX…)" aria-label="Прикрепить файл">${uiIcon("paperclip")}<input type="file" id="cb-md-doc-file" data-cb-file-upload="1" multiple hidden></label>
          <button type="button" class="cb-md-btn cb-md-h-btn${pop === "heading" ? " is-on" : ""}" data-a="ta-md-popover" data-pop="heading" data-fmt="heading" aria-expanded="${pop === "heading" ? "true" : "false"}" data-cb-tip="Подзаголовок (H1–H6)" aria-label="Уровень подзаголовка"><span class="cb-md-h-lbl">H</span></button>
          <button type="button" class="cb-md-btn" data-a="ta-md-fmt" data-fmt="quote" data-cb-tip="Цитата" aria-label="Цитата">${uiIcon("quote")}</button>
          <button type="button" class="cb-md-btn" data-a="ta-md-fmt" data-fmt="ulist" data-cb-tip="Маркированный список" aria-label="Список">${uiIcon("ul")}</button>
          <span class="cb-md-sep" aria-hidden="true"></span>
          <button type="button" class="cb-md-btn cb-md-src-btn${srcMode ? " is-on" : ""}" data-a="ta-md-source-toggle" data-cb-tip="${srcMode ? "Визуальный режим" : "Исходный Markdown"}" aria-label="Переключить режим Markdown" aria-pressed="${srcMode ? "true" : "false"}">MD</button>
        </div>
        ${isTheory ? `<div class="cb-md-blocks">
          <button type="button" class="cb-md-block-btn${ns.calloutEnabled ? " is-on" : ""}" data-a="ta-ns-callout-toggle" data-cb-tip="Блок памятки в конце шага" aria-pressed="${ns.calloutEnabled ? "true" : "false"}">${uiIcon("hint")}<span>Запомните сразу</span></button>
          <button type="button" class="cb-md-block-btn${ns.videoEnabled ? " is-on" : ""}" data-a="ta-ns-video-toggle" data-cb-tip="Ссылка на видео или презентацию" aria-pressed="${ns.videoEnabled ? "true" : "false"}">${uiIcon("link")}<span>Видео / ссылка</span></button>
        </div>` : ""}
        ${isCode ? `<div class="cb-md-blocks">
          <button type="button" class="cb-md-block-btn${ns.solutionEnabled ? " is-on" : ""}" data-a="ta-ns-solution-toggle" data-cb-tip="Код верного решения для проверки тестов" aria-pressed="${ns.solutionEnabled ? "true" : "false"}">${uiIcon("check")}<span>Эталонное решение</span></button>
          <button type="button" class="cb-md-block-btn${ns.explainEnabled ? " is-on" : ""}" data-a="ta-ns-explain-toggle" data-cb-tip="Пояснение для ученика после проверки" aria-pressed="${ns.explainEnabled ? "true" : "false"}">${uiIcon("hint")}<span>Разбор решения</span></button>
        </div>` : ""}
      </div>
      <div class="cb-md-palette-bar" data-pop-panel="color" role="group" aria-label="Цвет текста"${pop === "color" ? "" : " hidden"}>
        ${MD_COLORS.map((c) => `<button type="button" class="cb-md-swatch is-c-${c.id}" data-a="ta-md-color" data-color="${c.id}" data-cb-tip="${esc(c.label)}" aria-label="${esc(c.label)}"><span class="cb-md-dot"></span></button>`).join("")}
      </div>
      <div class="cb-md-palette-bar" data-pop-panel="bg" role="group" aria-label="Заливка маркером"${pop === "bg" ? "" : " hidden"}>
        ${MD_BGS.map((b) => `<button type="button" class="cb-md-swatch is-bg-${b.id}" data-a="ta-md-bg" data-bg="${b.id}" data-cb-tip="${esc(b.label)}" aria-label="${esc(b.label)}"><span class="cb-md-dot"></span></button>`).join("")}
      </div>
      <div class="cb-md-palette-bar cb-md-heading-bar" data-pop-panel="heading" role="group" aria-label="Уровень заголовка и сворачивание"${pop === "heading" ? "" : " hidden"}>
        <button type="button" class="cb-md-h-opt" data-a="ta-md-heading" data-level="0">Текст</button>
        <button type="button" class="cb-md-h-opt is-lvl-1" data-a="ta-md-heading" data-level="1">H1</button>
        <button type="button" class="cb-md-h-opt is-lvl-2" data-a="ta-md-heading" data-level="2">H2</button>
        <button type="button" class="cb-md-h-opt is-lvl-3" data-a="ta-md-heading" data-level="3">H3</button>
        <button type="button" class="cb-md-h-opt is-lvl-4" data-a="ta-md-heading" data-level="4">H4</button>
        <button type="button" class="cb-md-h-opt is-lvl-5" data-a="ta-md-heading" data-level="5">H5</button>
        <button type="button" class="cb-md-h-opt is-lvl-6" data-a="ta-md-heading" data-level="6">H6</button>
        <span class="cb-md-sep" aria-hidden="true"></span>
        <button type="button" class="cb-md-fold-act" data-a="ta-md-fold-all" data-fold="1">Свернуть все</button>
        <button type="button" class="cb-md-fold-act" data-a="ta-md-fold-all" data-fold="0">Развернуть</button>
      </div>
    </div>`;
  }

  function renderRichFieldHTML(opts) {
    const idAttr = opts.id ? ` id="${esc(opts.id)}"` : "";
    const val = String(opts.value || "");
    if (state.mdSourceMode) {
      if (opts.isInline) {
        return `<input class="ta-input" data-ta-input="${esc(opts.fieldKey)}"${opts.bulletIdx != null ? ` data-bullet-idx="${opts.bulletIdx}"` : ""} value="${esc(val)}" placeholder="${esc(opts.placeholder)}">`;
      }
      const isCompact = Number(opts.rows || 4) <= 2;
      const rawLines = val ? val.split("\n").length : 0;
      const dynRows = isCompact ? Math.max(2, Math.min(10, rawLines + 1)) : Math.max(10, Math.min(28, rawLines + 3));
      return `<textarea class="cb-notch-textarea${isCompact ? " is-compact" : ""}"${idAttr} data-ta-input="${esc(opts.fieldKey)}" data-autogrow="1" rows="${dynRows}" placeholder="${esc(opts.placeholder)}">${esc(val)}</textarea>`;
    }
    const empty = val.trim() ? "0" : "1";
    const minCls = opts.rows && opts.rows <= 2 ? " is-compact" : "";
    return `<div class="cb-md-live${opts.isInline ? " is-inline" : minCls}"${idAttr} contenteditable="true" role="textbox"${opts.isInline ? "" : ' aria-multiline="true"'} data-ta-md-live="${esc(opts.fieldKey)}"${opts.bulletIdx != null ? ` data-bullet-idx="${opts.bulletIdx}"` : ""} data-placeholder="${esc(opts.placeholder)}" data-empty="${empty}">${TA.markdownToEditableHTML(val, opts.isInline)}</div>`;
  }

  function renderStepEditorFieldsHTML(ns) {
    if (!ns) return "";
    if (ns.kind === "theory") {
      const bullets = Array.isArray(ns.bullets) && ns.bullets.length ? ns.bullets : [""];
      const coOn = !!ns.calloutEnabled;
      const bulOn = !!ns.bulletsEnabled;
      const vidOn = !!ns.videoEnabled;
      const coTone = ns.calloutTone === "warn" ? "warn" : "accent";
      return `<fieldset class="cb-notch-field is-textarea">
          <legend><label for="cb-ns-body">Основной текст</label></legend>
          ${renderRichFieldHTML({ id: "cb-ns-body", fieldKey: "nsBody", value: ns.body, rows: 4, placeholder: "Раскройте правило, определение, таблицу или пример..." })}
        </fieldset>
        ${bulOn ? `<div class="cb-opt-section">
          <div class="ta-row-between">
            <span class="cb-opt-sec-title">${uiIcon("ul")}<span>Ключевые пункты (список)</span></span>
            <button type="button" class="cb-step-mini-btn" data-a="ta-ns-bullets-toggle" aria-label="Скрыть ключевые пункты" data-cb-tip="Скрыть блок">${uiIcon("close")}</button>
          </div>
          <div class="cb-bullets-list">
            ${bullets.map((bVal, bi) => `<div class="cb-opt-row">
              <span class="cb-bullet-dot" aria-hidden="true"></span>
              ${renderRichFieldHTML({ fieldKey: "nsBullet", bulletIdx: bi, value: bVal, isInline: true, placeholder: `Пункт ${bi + 1}: термин или тезис...` })}
              ${bullets.length > 1 ? `<button type="button" class="btn ghost sm" data-a="ta-ns-bullet-del" data-bullet-idx="${bi}" aria-label="Удалить пункт">×</button>` : ""}
            </div>`).join("")}
          </div>
          <div><button type="button" class="btn ghost sm" data-a="ta-ns-bullet-add">+ Добавить пункт</button></div>
        </div>` : ""}
        ${coOn ? `<div class="cb-callout-editor${coTone === "warn" ? " is-warn" : ""}">
          <div class="ta-row-between">
            <span class="cb-callout-head-lbl">${uiIcon(coTone === "warn" ? "alert" : "hint")}<span>Блок «Запомните сразу»</span></span>
            <div class="row" style="gap:6px;align-items:center">
              <div class="cb-chip-row">
                <button type="button" class="cb-pick-chip${coTone === "accent" ? " is-on" : ""}" data-a="ta-ns-callout-tone" data-tone="accent">Запомните сразу</button>
                <button type="button" class="cb-pick-chip${coTone === "warn" ? " is-on" : ""}" data-a="ta-ns-callout-tone" data-tone="warn">Важно / исключение</button>
              </div>
              <button type="button" class="cb-step-mini-btn" data-a="ta-ns-callout-toggle" aria-label="Скрыть блок «Запомните сразу»" data-cb-tip="Скрыть блок">${uiIcon("close")}</button>
            </div>
          </div>
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-co-title">Заголовок памятки</label></legend>
            <input class="cb-notch-input" id="cb-ns-co-title" data-ta-input="nsCalloutTitle" value="${esc(ns.calloutTitle || "Запомните сразу")}" placeholder="Запомните сразу">
          </fieldset>
          <fieldset class="cb-notch-field is-textarea">
            <legend><label for="cb-ns-co-text">Текст памятки</label></legend>
            ${renderRichFieldHTML({ id: "cb-ns-co-text", fieldKey: "nsCalloutText", value: ns.calloutText || "", rows: 2, placeholder: "Ключевая формула, правило или ориентир — отображается в цветной плашке..." })}
          </fieldset>
        </div>` : ""}
        ${vidOn ? `<div class="cb-opt-section cb-opt-video">
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-video">Ссылка на видео или презентацию</label></legend>
            <input class="cb-notch-input" id="cb-ns-video" data-ta-input="nsVideo" value="${esc(ns.videoUrl || "")}" placeholder="https://...">
          </fieldset>
          <button type="button" class="cb-step-mini-btn" data-a="ta-ns-video-toggle" aria-label="Убрать ссылку" data-cb-tip="Скрыть поле">${uiIcon("close")}</button>
        </div>` : ""}`;
    }
    if (ns.kind === "homework") {
      const deadlineIso = normalizeDeadlineDateIso(ns.deadline);
      const isAutoCheck = ns.checkMode === "auto";
      const hwFiles = Array.isArray(ns.hwFiles) ? ns.hwFiles : [];
      const hwUploading = !!ns.hwUploading;
      const hwEdChipsHtml = renderHwFileChipsHTML(hwFiles, "ta-ns-hw-file-del", "", "cb-mat-file-chips");
      const hwEdProgressHtml = hwUploading
        ? `<div class="cb-mat-upload-prog">
            <div class="cb-mat-upload-meta"><span>Загрузка ${esc(ns.hwUploadName || "файла")}…</span><b class="num">${esc(String(ns.hwUploadPct || 0))}%</b></div>
            <div class="cb-mat-upload-track"><span style="width:${Math.max(4, Number(ns.hwUploadPct) || 0)}%"></span></div>
            ${ns.hwUploadStats ? `<div class="small muted">${esc(ns.hwUploadStats)}</div>` : ""}
          </div>`
        : "";
      return `<fieldset class="cb-notch-field is-textarea">
          <legend><label for="cb-ns-body">Задание и требования</label></legend>
          ${renderRichFieldHTML({ id: "cb-ns-body", fieldKey: "nsBody", value: ns.body, rows: 4, placeholder: "Что нужно сделать ученику и что приложить к ответу" })}
        </fieldset>
        <div class="cb-hw-drop cb-mat-drop${hwUploading ? " is-busy" : ""}" data-cb-hw-editor-drop="1">
          <div class="cb-mat-drop-info">
            ${uiIcon("paperclip")}
            <span><b>Любой файл до 5 ГБ</b> <span class="muted">· перетащите сюда или выберите</span></span>
          </div>
          <label class="btn soft sm cb-mat-pick-btn">
            <span>${hwUploading ? "Загрузка…" : "Выбрать файл"}</span>
            <input type="file" id="cb-ns-hw-file" data-cb-ns-hw-upload="1" multiple hidden${hwUploading ? " disabled" : ""}>
          </label>
        </div>
        ${hwEdProgressHtml}${hwEdChipsHtml}
        <div class="cb-hw-check-row">
          <button type="button" class="cb-hw-check-btn${isAutoCheck ? " is-auto" : " is-manual"}" id="cb-ns-check-mode" data-a="ta-ns-hw-check-toggle" aria-pressed="${isAutoCheck ? "true" : "false"}">
            <span class="cb-hw-check-switch" aria-hidden="true"><span></span></span>
            <span class="cb-hw-check-copy">
              <b>${isAutoCheck ? "Автопроверка задания" : "Ручная проверка"}</b>
              <span class="small muted">${isAutoCheck ? "Проверяется автоматически при сдаче" : "Сданные работы попадают в раздел «Проверка»"}</span>
            </span>
          </button>
        </div>
        <div class="ta-two-cols">
          <fieldset class="cb-notch-field is-date">
            <legend><label for="cb-ns-deadline">Срок сдачи (необязательно)</label></legend>
            <div class="cb-notch-date-row">
              <input type="date" class="cb-notch-input cb-notch-date" id="cb-ns-deadline" data-ta-input="nsDeadline" value="${esc(deadlineIso)}">
              <button type="button" class="cb-date-clear-btn${deadlineIso ? "" : " is-hidden"}" id="cb-ns-deadline-clear" data-a="ta-ns-deadline-clear" aria-label="Очистить дату" title="Убрать срок сдачи"${deadlineIso ? "" : " hidden"}>${uiIcon("close")}</button>
            </div>
          </fieldset>
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-rubric">Критерии оценки (необязательно)</label></legend>
            <input class="cb-notch-input" id="cb-ns-rubric" data-ta-input="nsRubric" value="${esc(ns.rubricText || "")}" placeholder="Например: 5 б. решение + 5 б. пояснение">
          </fieldset>
        </div>`;
    }
    if (ns.kind === "code") {
      const langObj = getCodeLangObj(ns.lang);
      const tests = Array.isArray(ns.tests) && ns.tests.length ? ns.tests : [{ stdin: "", expected: "", hidden: false }];
      const openCnt = tests.filter((t) => t && !t.hidden).length;
      const hiddenCnt = tests.length - openCnt;
      const runSt = state.codeEditorRun;
      const isRunning = Boolean(runSt && runSt.running);
      const starterActs = `<button type="button" class="cb-code-ide-btn" data-a="ta-code-insert-tpl" data-target="starter" data-cb-tip="Вставить базовую заготовку для языка"><span>Шаблон</span></button>${langObj.runnable && !ns.solutionEnabled ? `<button type="button" class="cb-code-ide-btn cb-code-run-btn" data-a="ta-code-run-editor" data-source="starter" data-cb-tip="Запустить код на тест-кейсах (⌘Enter)"${isRunning ? " disabled" : ""}>${uiIcon("play")}<span>${isRunning ? "…" : "Проверить"}</span></button>` : ""}<button type="button" class="cb-code-ide-btn" data-a="ta-code-copy" data-target="starter" data-cb-tip="Скопировать код" aria-label="Скопировать стартовый шаблон">${uiIcon("copy")}</button>${String(ns.starterCode || "").trim() ? `<button type="button" class="cb-code-ide-btn is-muted" data-a="ta-code-clear" data-target="starter" data-cb-tip="Очистить поле" aria-label="Очистить шаблон">${uiIcon("close")}</button>` : ""}`;
      const solActs = `${langObj.runnable ? `<button type="button" class="cb-code-ide-btn cb-code-run-btn" data-a="ta-code-run-editor" data-source="solution" data-cb-tip="Прогнать эталон по всем тестам (⌘Enter)"${isRunning ? " disabled" : ""}>${uiIcon("play")}<span>${isRunning ? "Проверяю…" : "Проверить эталон"}</span></button>` : ""}${String(ns.starterCode || "").trim() ? `<button type="button" class="cb-code-ide-btn" data-a="ta-code-copy-starter" data-cb-tip="Скопировать код из стартового шаблона"><span>Из шаблона</span></button>` : ""}<button type="button" class="cb-code-ide-btn is-muted" data-a="ta-ns-solution-toggle" data-cb-tip="Скрыть эталон" aria-label="Скрыть эталон">${uiIcon("close")}</button>`;

      let runBannerHtml = "";
      if (runSt && !runSt.running) {
        if (runSt.error) {
          runBannerHtml = `<div class="cb-code-run-banner is-err"><span>${uiIcon("alert")}<span>${esc(runSt.error)}</span></span><button type="button" class="cb-code-ide-btn" data-a="ta-code-run-clear">Сбросить</button></div>`;
        } else if (runSt.total > 0) {
          const staleMark = runSt.stale ? " · данные изменились" : "";
          const label = runSt.ok
            ? `Все тесты пройдены (${runSt.passed}/${runSt.total})${staleMark}`
            : `Пройдено ${runSt.passed} из ${runSt.total}${staleMark}`;
          runBannerHtml = `<div class="cb-code-run-banner ${runSt.ok ? "is-ok" : "is-bad"}"><span>${uiIcon(runSt.ok ? "check" : "alert")}<span>${esc(label)}</span></span><button type="button" class="cb-code-ide-btn" data-a="ta-code-run-clear">Скрыть</button></div>`;
        }
      }

      return `<div class="cb-code-lang-bar">
          <div class="cb-chip-row" role="group" aria-label="Язык программирования">
            ${CODE_LANGS.map((l) => `<button type="button" class="cb-pick-chip${langObj.id === l.id ? " is-on" : ""}" data-a="ta-step-lang-pick" data-lang="${esc(l.id)}">${esc(l.label)}</button>`).join("")}
          </div>
          <span class="cb-code-env-pill${langObj.runnable ? " is-auto" : ""}">${langObj.runnable ? "Автопроверка Python" : "Проверка преподавателем"}</span>
        </div>
        <fieldset class="cb-notch-field is-textarea">
          <legend><label for="cb-ns-prompt">Условие задачи</label></legend>
          ${renderRichFieldHTML({ id: "cb-ns-prompt", fieldKey: "nsPrompt", value: ns.prompt, rows: 3, placeholder: "Опишите входные данные, ограничения и какой результат должна вернуть программа" })}
        </fieldset>
        ${TA.renderCodeIdeHTML({
          id: "cb-ns-code",
          inputKey: "nsCode",
          ideRole: "starter",
          langId: langObj.id,
          label: "Стартовый шаблон",
          value: ns.starterCode || "",
          placeholder: "# Заготовка, которую увидит ученик (можно оставить пустой)",
          headerActionsHtml: starterActs,
          minRows: 5
        })}
        ${ns.solutionEnabled ? TA.renderCodeIdeHTML({
          id: "cb-ns-solution",
          inputKey: "nsSolution",
          ideRole: "solution",
          langId: langObj.id,
          label: "Эталонное решение (скрыто от ученика)",
          value: ns.solutionCode || "",
          placeholder: "# Полное верное решение — удобно сразу проверить на тестах ниже",
          headerActionsHtml: solActs,
          minRows: 5
        }) : ""}
        <div class="cb-tests-box">
          <div class="cb-tests-head">
            <div class="cb-tests-title-wrap">
              <span class="cb-opt-sec-title">${uiIcon("list")}<span>Тест-кейсы проверки</span></span>
              <span class="cb-tests-summary tabular-nums">Открытых: ${openCnt} · Скрытых: ${hiddenCnt}</span>
            </div>
            <div class="cb-tests-head-acts">
              ${langObj.runnable ? `<button type="button" class="btn soft sm" data-a="ta-code-run-editor" data-source="auto" data-cb-tip="Проверить код на тест-кейсах (⌘Enter)"${isRunning ? " disabled" : ""}>${uiIcon("play")}<span>${isRunning ? "Проверяю…" : "Запустить тесты"}</span></button>` : ""}
              <button type="button" class="btn ghost sm" data-a="ta-step-test-add"${tests.length >= 12 ? " disabled" : ""}>+ Добавить тест</button>
            </div>
          </div>
          ${runBannerHtml}
          <div class="cb-tc-list">
            ${tests.map((t, ti) => {
              const r = (runSt && !runSt.running && runSt.resultsByIdx) ? runSt.resultsByIdx[ti] : null;
              const statusCls = r ? (r.passed ? " is-pass" : " is-fail") : "";
              const hiddenCls = t.hidden ? " is-hidden" : "";
              const statusPill = r
                ? `<span class="cb-tc-res-pill ${r.passed ? "is-ok" : "is-bad"} tabular-nums">${r.passed ? `✓ ${r.timeMs} мс` : `✕ ${r.error ? "Ошибка" : "Не совпало"} · ${r.timeMs} мс`}</span>`
                : "";
              const diffHtml = r && !r.passed
                ? `<div class="cb-tc-diff">${r.error ? esc(r.error) : `Получено: <code>${esc(r.actual || "(пусто)")}</code>`}</div>`
                : "";
              return `<div class="cb-tc-card${hiddenCls}${statusCls}">
                <div class="cb-tc-head">
                  <div class="cb-tc-title">
                    <span class="cb-tc-num tabular-nums">Тест #${ti + 1}</span>
                    ${statusPill}
                  </div>
                  <div class="cb-tc-acts">
                    <button type="button" class="cb-tc-vis-btn${t.hidden ? " is-on" : ""}" data-a="ta-step-test-hidden" data-test-idx="${ti}" aria-pressed="${t.hidden ? "true" : "false"}" data-cb-tip="${t.hidden ? "Виден только при проверке" : "Показывается ученику как пример"}">${uiIcon(t.hidden ? "eyeOff" : "eye")}<span>${t.hidden ? "Скрытый" : "Открытый"}</span></button>
                    <button type="button" class="cb-tc-icon-btn" data-a="ta-step-test-dup" data-test-idx="${ti}" data-cb-tip="Дублировать тест" aria-label="Дублировать тест #${ti + 1}"${tests.length >= 12 ? " disabled" : ""}>${uiIcon("copy")}</button>
                    ${tests.length > 1 ? `<button type="button" class="cb-tc-icon-btn is-del" data-a="ta-step-test-del" data-test-idx="${ti}" data-cb-tip="Удалить тест" aria-label="Удалить тест #${ti + 1}">${uiIcon("close")}</button>` : ""}
                  </div>
                </div>
                <div class="cb-tc-grid">
                  <div class="cb-tc-field">
                    <span class="cb-tc-lbl">Ввод (stdin)</span>
                    <textarea class="cb-tc-area" data-ta-input="nsTestIn" data-test-idx="${ti}" rows="2" spellcheck="false" placeholder="Например: 5\n1 2 3 4 5">${esc(t.stdin || "")}</textarea>
                  </div>
                  <div class="cb-tc-field">
                    <span class="cb-tc-lbl">Ожидаемый вывод</span>
                    <textarea class="cb-tc-area" data-ta-input="nsTestOut" data-test-idx="${ti}" rows="2" spellcheck="false" placeholder="Например: 6">${esc(t.expected || "")}</textarea>
                  </div>
                </div>
                ${diffHtml}
              </div>`;
            }).join("")}
          </div>
        </div>
        ${ns.explainEnabled ? `<div class="cb-opt-section">
          <div class="ta-row-between">
            <span class="cb-opt-sec-title">${uiIcon("hint")}<span>Разбор решения (показывается ученику после проверки)</span></span>
            <button type="button" class="cb-step-mini-btn" data-a="ta-ns-explain-toggle" aria-label="Скрыть разбор решения" data-cb-tip="Скрыть блок">${uiIcon("close")}</button>
          </div>
          <fieldset class="cb-notch-field is-textarea">
            <legend><label for="cb-ns-explain">Текст разбора</label></legend>
            <textarea class="cb-notch-textarea" id="cb-ns-explain" data-ta-input="nsExplain" rows="2" placeholder="Объясните идею алгоритма, асимптотику или частые ошибки...">${esc(ns.explain || "")}</textarea>
          </fieldset>
        </div>` : ""}`;
    }

    const qt = ns.qtype || "single";
    let quizBody = "";
    if (qt === "single" || qt === "multi") {
      const opts = Array.isArray(ns.options) && ns.options.length ? ns.options : ["", "", ""];
      const correctSet = new Set(Array.isArray(ns.correctIndices) ? ns.correctIndices : [0]);
      quizBody = `<div class="cb-field">
          <span class="cb-label">Варианты ответа <span class="muted">(отметьте один или несколько верных)</span></span>
          <div class="cb-opt-list">
            ${opts.map((optVal, oi) => {
              const isOk = correctSet.has(oi);
              return `<div class="cb-opt-row">
                <button type="button" class="cb-opt-check${isOk ? " is-correct" : ""}" data-a="ta-step-opt-toggle" data-opt-idx="${oi}" aria-pressed="${isOk ? "true" : "false"}" title="Отметить как верный ответ">${isOk ? "✓" : ""}</button>
                <input class="ta-input" data-ta-input="nsOpt" data-opt-idx="${oi}" value="${esc(optVal)}" placeholder="Вариант ${oi + 1}">
                ${opts.length > 2 ? `<button type="button" class="btn ghost sm" data-a="ta-step-opt-del" data-opt-idx="${oi}" aria-label="Удалить вариант">×</button>` : ""}
              </div>`;
            }).join("")}
          </div>
          <div><button type="button" class="btn ghost sm" data-a="ta-step-opt-add">+ Добавить вариант</button></div>
        </div>`;
    } else if (qt === "input") {
      quizBody = `<fieldset class="cb-notch-field">
          <legend><label for="cb-ns-answer">Правильный ответ (через ; если несколько)</label></legend>
          <input class="cb-notch-input" id="cb-ns-answer" data-ta-input="nsAnswer" value="${esc(ns.answer)}" placeholder="Например: 42 или 0,25; 0.25">
        </fieldset>`;
    } else if (qt === "match") {
      const pairs = Array.isArray(ns.pairs) && ns.pairs.length ? ns.pairs : [{ l: "", r: "" }, { l: "", r: "" }];
      quizBody = `<div class="cb-field">
          <span class="cb-label">Пары соответствия <span class="muted">(при показе ученику правый столбец перемешается сам)</span></span>
          <div class="cb-opt-list">
            ${pairs.map((pair, pi) => `<div class="cb-pair-row">
              <input class="ta-input" data-ta-input="nsPairL" data-pair-idx="${pi}" value="${esc(pair.l || "")}" placeholder="Понятие ${pi + 1}">
              <span class="muted cb-pair-arrow">↔</span>
              <input class="ta-input" data-ta-input="nsPairR" data-pair-idx="${pi}" value="${esc(pair.r || "")}" placeholder="Соответствие ${pi + 1}">
              ${pairs.length > 2 ? `<button type="button" class="btn ghost sm" data-a="ta-step-pair-del" data-pair-idx="${pi}" aria-label="Удалить пару">×</button>` : ""}
            </div>`).join("")}
          </div>
          <div><button type="button" class="btn ghost sm" data-a="ta-step-pair-add">+ Добавить пару</button></div>
        </div>`;
    } else if (qt === "order") {
      const items = Array.isArray(ns.orderItems) && ns.orderItems.length ? ns.orderItems : ["", "", ""];
      quizBody = `<div class="cb-field">
          <span class="cb-label">Шаги в правильном порядке <span class="muted">(ученик увидит их вперемешку)</span></span>
          <div class="cb-opt-list">
            ${items.map((itemVal, oi) => `<div class="cb-opt-row">
              <span class="cb-step-num">${oi + 1}</span>
              <input class="ta-input" data-ta-input="nsOrderItem" data-order-idx="${oi}" value="${esc(itemVal)}" placeholder="Шаг ${oi + 1}">
              ${items.length > 2 ? `<button type="button" class="btn ghost sm" data-a="ta-step-order-del" data-order-idx="${oi}" aria-label="Удалить шаг">×</button>` : ""}
            </div>`).join("")}
          </div>
          <div><button type="button" class="btn ghost sm" data-a="ta-step-order-add">+ Добавить пункт</button></div>
        </div>`;
    } else if (qt === "classify") {
      const cats = Array.isArray(ns.classifyCats) && ns.classifyCats.length >= 2 ? ns.classifyCats : ["Верно", "Неверно"];
      const rows = Array.isArray(ns.classifyRows) && ns.classifyRows.length ? ns.classifyRows : [{ text: "", answer: 0 }, { text: "", answer: 1 }];
      quizBody = `<div class="ta-two-cols">
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-cat0">Категория 1</label></legend>
            <input class="cb-notch-input" id="cb-ns-cat0" data-ta-input="nsCatName" data-cat-idx="0" value="${esc(cats[0])}" placeholder="Верно">
          </fieldset>
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-cat1">Категория 2</label></legend>
            <input class="cb-notch-input" id="cb-ns-cat1" data-ta-input="nsCatName" data-cat-idx="1" value="${esc(cats[1])}" placeholder="Неверно">
          </fieldset>
        </div>
        <div class="cb-field">
          <span class="cb-label">Примеры и верная категория</span>
          <div class="cb-opt-list">
            ${rows.map((r, ri) => `<div class="cb-classify-row">
              <input class="ta-input" data-ta-input="nsClassifyText" data-cls-idx="${ri}" value="${esc(r.text || "")}" placeholder="Утверждение или пример ${ri + 1}">
              <div class="cb-classify-toggle">
                ${[0, 1].map((ci) => `<button type="button" class="cb-pick-chip${Number(r.answer) === ci ? " is-on" : ""}" data-a="ta-step-classify-cat" data-cls-idx="${ri}" data-cat-idx="${ci}">${esc(cats[ci] || (ci === 0 ? "1" : "2"))}</button>`).join("")}
              </div>
              ${rows.length > 1 ? `<button type="button" class="btn ghost sm" data-a="ta-step-classify-del" data-cls-idx="${ri}" aria-label="Удалить пример">×</button>` : ""}
            </div>`).join("")}
          </div>
          <div><button type="button" class="btn ghost sm" data-a="ta-step-classify-add">+ Добавить пример</button></div>
        </div>`;
    } else if (qt === "gaps") {
      quizBody = `<fieldset class="cb-notch-field is-textarea">
          <legend><label for="cb-ns-gaps-text">Текст с пропусками в [квадратных скобках]</label></legend>
          <textarea class="cb-notch-textarea" id="cb-ns-gaps-text" data-ta-input="nsGapsText" rows="3" placeholder="Например: Утром туристы любовались з[а]рницей, прот[и]рали стёкла и заг[о]рали на привале.">${esc(ns.gapsText || "")}</textarea>
        </fieldset>
        <div><button type="button" class="btn ghost sm" data-a="ta-step-gap-insert">+ Вставить пропуск [ ]</button></div>
        <fieldset class="cb-notch-field">
          <legend><label for="cb-ns-gaps-dist">Лишние варианты (через запятую, необязательно)</label></legend>
          <input class="cb-notch-input" id="cb-ns-gaps-dist" data-ta-input="nsGapsDistractors" value="${esc(ns.gapsDistractors || "")}" placeholder="Например: е, о">
        </fieldset>
        <div class="cb-gaps-preview-box" id="cb-ns-gaps-preview">${renderGapsPreviewSummaryHTML(ns.gapsText, ns.gapsDistractors)}</div>`;
    } else if (qt === "punct") {
      const pParsed = parsePunctTemplate(ns.punctText, ns.punctAnswer);
      const nextNum = (pParsed.digits.length ? pParsed.digits[pParsed.digits.length - 1] : 0) + 1;
      quizBody = `<fieldset class="cb-notch-field is-textarea">
          <legend><label for="cb-ns-punct-text">Предложение с позициями (1), (2), (3)…</label></legend>
          <textarea class="cb-notch-textarea" id="cb-ns-punct-text" data-ta-input="nsPunctText" rows="3" placeholder="Например: На ярмарке продавали как платки (1) так и шкатулки (2) а дети покупали (3) и пряники (4) и леденцы.">${esc(ns.punctText || "")}</textarea>
        </fieldset>
        <div><button type="button" class="btn ghost sm" id="cb-ns-punct-insert" data-a="ta-step-punct-insert">+ Вставить позицию (${nextNum})</button></div>
        <div class="cb-field" id="cb-ns-punct-digits">${renderPunctDigitsPickerHTML(ns.punctText, ns.punctAnswer)}</div>`;
    }

    return `<fieldset class="cb-notch-field is-textarea">
        <legend><label for="cb-ns-prompt">Вопрос или условие</label></legend>
        ${renderRichFieldHTML({ id: "cb-ns-prompt", fieldKey: "nsPrompt", value: ns.prompt, rows: 2, placeholder: "Сформулируйте вопрос для ученика" })}
      </fieldset>
      ${quizBody}
      <fieldset class="cb-notch-field">
        <legend><label for="cb-ns-explain">Пояснение после проверки (необязательно)</label></legend>
        <input class="cb-notch-input" id="cb-ns-explain" data-ta-input="nsExplain" value="${esc(ns.explain)}" placeholder="Кратко поясните, почему ответ именно такой">
      </fieldset>`;
  }

  function renderNewCourseBoxHTML() {
    if (!state.courseFormOpen) return "";
    return renderUnifiedCourseStudioHTML(getActiveStudioCourse(), "create");
  }

  function renderMatFormBoxHTML(cur) {
    if (!cur || !state.matFormOpen) return "";
    const nm = state.newMat || {};
    const files = Array.isArray(nm.files) ? nm.files : [];
    const uploading = !!nm.uploading;
    return `<form class="cb-mat-form" data-f="ta-mat-form" data-id="${esc(cur.id)}">
      <fieldset class="stu-notch-field">
        <legend><label for="cb-nm-title">Название</label></legend>
        <input class="stu-notch-input" id="cb-nm-title" data-ta-input="nmTitle" value="${esc(nm.title || "")}" placeholder="Название материала"${files.length ? "" : " required"}>
      </fieldset>
      <fieldset class="stu-notch-field is-textarea">
        <legend><label for="cb-nm-content">Описание</label></legend>
        <textarea class="stu-notch-textarea" id="cb-nm-content" data-ta-input="nmContent" rows="2" placeholder="Короткое описание, тезисы или ссылки (необязательно)">${esc(nm.contentMd || "")}</textarea>
      </fieldset>
      <div class="cb-mat-drop${uploading ? " is-busy" : ""}">
        <div class="cb-mat-drop-info">
          ${uiIcon("paperclip")}
          <span><b>Любой файл до 5 ГБ</b> <span class="muted">· перетащите сюда или выберите</span></span>
        </div>
        <label class="btn soft sm cb-mat-pick-btn">
          <span>${uploading ? "Загрузка…" : "Добавить файл"}</span>
          <input type="file" data-cb-mat-file-upload="1" multiple hidden${uploading ? " disabled" : ""}>
        </label>
      </div>
      ${uploading ? `<div class="cb-mat-upload-prog${nm.uploadPaused ? " is-paused" : ""}">
        <div class="cb-mat-upload-meta">
          <div class="cb-mat-upload-left">
            <span class="small cb-mat-upload-name">${esc(nm.uploadName || "Файл")}</span>
            <span class="cb-mat-upload-pill" id="cb-mat-upload-status">${esc(nm.uploadStateLabel || "")}</span>
          </div>
          <div class="cb-mat-upload-right">
            <span class="small muted tabular-nums" id="cb-mat-upload-pct">${Number(nm.uploadPct) || 0}%</span>
            <button type="button" class="btn soft sm cb-mat-upload-ctl" data-a="ta-mat-upload-pause">${nm.uploadPaused ? "Продолжить" : "Пауза"}</button>
            <button type="button" class="cb-mat-file-del" data-a="ta-mat-upload-cancel" aria-label="Отменить загрузку" title="Отменить загрузку">${GHOST_CLOSE_SVG}</button>
          </div>
        </div>
        <div class="cb-mat-upload-track${nm.uploadPaused ? " is-paused" : ""}"><span id="cb-mat-upload-bar" style="width:${Number(nm.uploadPct) || 0}%"></span></div>
        <div class="cb-mat-upload-stats small muted tabular-nums" id="cb-mat-upload-stats">${esc(nm.uploadStats || "")}</div>
      </div>` : ""}
      ${files.length ? `<div class="cb-mat-file-chips">
        ${files.map((f, idx) => `<span class="cb-mat-file-chip">
          ${uiIcon("doc")}
          <span class="cb-mat-file-name">${esc(f.name)}</span>
          ${f.sizeLabel ? `<span class="small muted tabular-nums">${esc(f.sizeLabel)}</span>` : ""}
          <button type="button" class="cb-mat-file-del" data-a="ta-mat-file-remove" data-idx="${idx}" aria-label="Убрать файл" title="Убрать файл">${GHOST_CLOSE_SVG}</button>
        </span>`).join("")}
      </div>` : ""}
      <div class="row" style="gap:6px;justify-content:flex-end">
        <button type="button" class="btn ghost sm" data-a="ta-mat-form-toggle">Отмена</button>
        <button type="submit" class="btn primary sm"${uploading ? " disabled" : ""}>Сохранить</button>
      </div>
    </form>`;
  }

  function renderCoursesTabHTML() {
    const courses = state.data.courses || [];
    const cur = courses.find((c) => c.id === state.activeCourseId) || courses[0] || null;
    if (state.courseFormOpen) return renderNewCourseBoxHTML();
    const courseDetails = cur
      ? `<div class="ta-card">
          <div class="ta-row-between">
            <b>${esc(cur.title)} (${esc(cur.inviteCode || cur.code || "")})</b>
            <span class="ta-pill">Группы: ${esc(courseDisplayGroups(cur).join(", ") || "—")}</span>
          </div>
          <div class="small muted">${esc(cur.description || "Курс преподавателя с уроками и заданиями.")}</div>
          <div class="row" style="gap:6px;flex-wrap:wrap">
            <button type="button" class="btn soft sm" data-a="go" data-v="tutor-courses">Открыть в «Курсах»</button>
          </div>
        </div>`
      : "";
    return `<div class="ta-row-between">
        <div class="row" style="gap:6px;flex-wrap:wrap">${courses.map((c) => `<button type="button" class="chip-btn${cur && c.id === cur.id ? " on" : ""}" data-a="ta-course-select" data-id="${esc(c.id)}">${esc(c.title)}</button>`).join("")}</div>
        <button type="button" class="btn primary sm" data-a="ta-course-form-toggle">+ Новый курс</button>
      </div>
      ${courseDetails}`;
  }

  function normalizeSdoCategoryPath(rawPath) {
    const parts = String(rawPath || "").split(" / ").map((s) => s.trim()).filter(Boolean);
    if (!parts.length) return "";
    if (parts.length === 4 && /^(Бакалавриат|Магистратура|Специалитет)$/i.test(parts[1]) && /^\d+\s*курс$/i.test(parts[3])) {
      return `${parts[0]} / ${parts[1]} / ${parts[3]}`;
    }
    return parts.join(" / ");
  }

  function resolveCourseCategoryPath(course) {
    if (!course) return "Общие дисциплины";
    const explicit = normalizeSdoCategoryPath(course.categoryPath || "");
    if (explicit) return explicit;
    const defs = SVFU_SDO_DEFAULT_PATHS || {};
    if (course.id && defs[course.id]) return normalizeSdoCategoryPath(defs[course.id]);
    const grpStr = courseDisplayGroups(course).join(" ");
    if (/ИВТ/i.test(grpStr) && defs.db) return normalizeSdoCategoryPath(defs.db);
    if (/ПИ/i.test(grpStr) && defs.da) return normalizeSdoCategoryPath(defs.da);
    return "Общие дисциплины";
  }

  function courseMatchesSdoPath(course, sdoPath) {
    const p = normalizeSdoCategoryPath(sdoPath);
    if (!p) return true;
    const cp = resolveCourseCategoryPath(course);
    return cp === p || cp.startsWith(p + " / ");
  }

  function buildSdoRuntimeTree(courses) {
    const rawTree = Array.isArray(SVFU_SDO_TREE) ? SVFU_SDO_TREE : [];
    const byPath = new Map();

    function cloneBranch(srcList, parentPath, depth) {
      return (Array.isArray(srcList) ? srcList : []).map((src) => {
        const path = parentPath ? `${parentPath} / ${src.name}` : src.name;
        const node = {
          name: src.name,
          path,
          depth,
          children: [],
          directCourses: [],
          courseCount: 0
        };
        byPath.set(path, node);
        node.children = cloneBranch(src.children, path, depth + 1);
        return node;
      });
    }

    const roots = cloneBranch(rawTree, "", 0);

    function ensurePathNode(pathStr) {
      const parts = normalizeSdoCategoryPath(pathStr).split(" / ").filter(Boolean);
      if (!parts.length) return null;
      let parentArr = roots;
      let acc = "";
      let curNode = null;
      for (let i = 0; i < parts.length; i++) {
        acc = acc ? `${acc} / ${parts[i]}` : parts[i];
        let existing = byPath.get(acc);
        if (!existing) {
          existing = { name: parts[i], path: acc, depth: i, children: [], directCourses: [], courseCount: 0 };
          byPath.set(acc, existing);
          parentArr.push(existing);
        }
        curNode = existing;
        parentArr = existing.children;
      }
      return curNode;
    }

    const directCounts = new Map();
    for (const c of (Array.isArray(courses) ? courses : [])) {
      const cp = resolveCourseCategoryPath(c);
      if (!cp) continue;
      const node = ensurePathNode(cp);
      if (node) node.directCourses.push(c);
      directCounts.set(cp, (directCounts.get(cp) || 0) + 1);
    }

    const flatList = [];
    function tally(node) {
      flatList.push(node);
      let sum = directCounts.get(node.path) || 0;
      for (const ch of node.children) {
        sum += tally(ch);
      }
      node.courseCount = sum;
      return sum;
    }
    for (const r of roots) tally(r);

    return { roots, byPath, flatList };
  }

  function expandSdoAncestors(pathStr) {
    if (!state.sdoExpanded || typeof state.sdoExpanded !== "object") state.sdoExpanded = {};
    const parts = String(pathStr || "").split(" / ").filter(Boolean);
    let acc = "";
    for (let i = 0; i < parts.length - 1; i++) {
      acc = acc ? `${acc} / ${parts[i]}` : parts[i];
      state.sdoExpanded[acc] = true;
    }
  }

  function sdoSvg(name) {
    if (name === "home") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.8V20h5v-5h4v5h5V9.8"/></svg>`;
    }
    if (name === "chevDown") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>`;
    }
    if (name === "chevRight") {
      return `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>`;
    }
    if (name === "chevLeft") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>`;
    }
    if (name === "check") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>`;
    }
    if (name === "gridAll") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>`;
    }
    if (name === "courseNodes") {
      return `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="7" cy="12" r="2.2"/><circle cx="15" cy="7" r="2.2"/><circle cx="15" cy="17" r="2.2"/><path d="M9 10.8 13.1 8.2M9 13.2l4.1 2.6"/></svg>`;
    }
    if (name === "info") {
      return `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 7.8h.01"/></svg>`;
    }
    return "";
  }

  function renderSdoCascadingPickerHTML(opts) {
    opts = opts || {};
    const courses = Array.isArray(opts.courses) ? opts.courses : [];
    const sdoCtx = opts.sdoCtx || buildSdoRuntimeTree(courses);
    const idPrefix = String(opts.idPrefix || "cb-sdo-cat");
    const selPath = String(opts.selectedPath || "").trim();
    const selParts = selPath ? selPath.split(" / ").filter(Boolean) : [];
    const trigTitle = selParts.length ? selParts[0] : (opts.emptyTitle || "Категории курсов");
    const trigSub = selParts.length > 1
      ? (selParts.length === 2 ? selParts[1] : `${selParts[1]} · ${selParts[selParts.length - 1]}`)
      : (opts.emptySub || "");

    let popHTML = "";
    if (opts.isOpen) {
      const browsePath = String(opts.browsePath || "").trim();
      const browseNode = browsePath && sdoCtx.byPath.has(browsePath) ? sdoCtx.byPath.get(browsePath) : null;
      const slideCls = opts.slideDir === "forward" ? " is-slide-fwd" : (opts.slideDir === "back" ? " is-slide-back" : "");

      let bodyHTML = "";
      if (browseNode) {
        const browseParts = browseNode.path.split(" / ").filter(Boolean);
        const branchCtx = browseParts.length > 1 ? browseParts[0] : "";
        const children = Array.isArray(browseNode.children) ? browseNode.children : [];
        const directCourses = opts.allowCourseLeaves && Array.isArray(browseNode.directCourses) ? browseNode.directCourses : [];
        const isBranchSelected = selPath === browseNode.path;
        bodyHTML = `<div class="cb-sdo-pop-view${slideCls}">
          <div class="cb-sdo-pop-head">
            <button type="button" class="cb-sdo-pop-back" data-a="${esc(opts.backAct)}">${sdoSvg("chevLeft")}<span>${esc(browseNode.name)}</span></button>
            ${branchCtx ? `<span class="cb-sdo-pop-ctx">${esc(branchCtx)}</span>` : ""}
          </div>
          ${opts.allowAllInBranch ? `<button type="button" class="cb-sdo-pop-opt is-branch-all${isBranchSelected ? " is-active" : ""}" data-a="${esc(opts.selectAct)}" data-path="${esc(browseNode.path)}">
            <span class="cb-sdo-pop-main">
              <b>Выбрать весь раздел</b>
              ${browseNode.courseCount > 0 ? `<span class="cb-sdo-pop-badge ta-num">${browseNode.courseCount}</span>` : ""}
            </span>
            <span class="cb-sdo-pop-right">${isBranchSelected ? sdoSvg("check") : ""}</span>
          </button><div class="cb-sdo-pop-sep"></div>` : ""}
          ${children.length ? `<div class="cb-sdo-pop-list">
            ${children.map((ch) => {
              const hasSubCats = Array.isArray(ch.children) && ch.children.length > 0;
              const hasLeaves = opts.allowCourseLeaves && Array.isArray(ch.directCourses) && ch.directCourses.length > 0;
              const hasSub = hasSubCats || hasLeaves;
              const isAct = selPath === ch.path || (hasSub && selPath.startsWith(ch.path + " / "));
              const rowAct = hasSub ? opts.enterAct : opts.selectAct;
              return `<button type="button" class="cb-sdo-pop-opt${isAct ? " is-active" : ""}" data-a="${esc(rowAct)}" data-path="${esc(ch.path)}">
                <span class="cb-sdo-pop-main">
                  <span class="cb-sdo-pop-name">${esc(ch.name)}</span>
                  ${ch.courseCount > 0 ? `<span class="cb-sdo-pop-badge ta-num">${ch.courseCount}</span>` : ""}
                </span>
                <span class="cb-sdo-pop-right">${isAct ? sdoSvg("check") : ""}${hasSub ? sdoSvg("chevRight") : ""}</span>
              </button>`;
            }).join("")}
          </div>` : ""}
          ${directCourses.length ? `${children.length ? '<div class="cb-sdo-pop-sep"></div>' : ""}<div class="cb-sdo-pop-sublabel">Предметы</div><div class="cb-sdo-pop-list">
            ${directCourses.map((c) => `<button type="button" class="cb-sdo-pop-opt is-course-leaf" data-a="${esc(opts.coursePickAct || "ta-sdo-course-pick")}" data-id="${esc(c.id)}" data-path="${esc(browseNode.path)}">
              <span class="cb-sdo-pop-main">
                <span class="cb-sdo-pop-course-ico" aria-hidden="true">${sdoSvg("courseNodes")}</span>
                <span class="cb-sdo-pop-name">${esc(c.title)}</span>
              </span>
              <span class="cb-sdo-pop-right">${sdoSvg("chevRight")}</span>
            </button>`).join("")}
          </div>` : ""}
          <div class="cb-sdo-pop-sep"></div>
          <button type="button" class="cb-sdo-pop-footer${!selPath ? " is-active" : ""}" data-a="${esc(opts.selectAct)}" data-path="">
            <span class="cb-sdo-pop-main">${sdoSvg("gridAll")}<span>${esc(opts.footerLabel || "Все категории курсов")}</span></span>
            <span class="cb-sdo-pop-right">${!selPath ? sdoSvg("check") : sdoSvg("chevRight")}</span>
          </button>
        </div>`;
      } else {
        bodyHTML = `<div class="cb-sdo-pop-view${slideCls}">
          <div class="cb-sdo-pop-title">Категории курсов</div>
          <div class="cb-sdo-pop-list">
            ${sdoCtx.roots.map((node) => {
              const hasSubCats = Array.isArray(node.children) && node.children.length > 0;
              const hasLeaves = opts.allowCourseLeaves && Array.isArray(node.directCourses) && node.directCourses.length > 0;
              const hasSub = hasSubCats || hasLeaves;
              const isAct = selPath === node.path || (hasSub && selPath.startsWith(node.path + " / "));
              const rowAct = hasSub ? opts.enterAct : opts.selectAct;
              return `<button type="button" class="cb-sdo-pop-opt${isAct ? " is-active" : ""}" data-a="${esc(rowAct)}" data-path="${esc(node.path)}">
                <span class="cb-sdo-pop-main">
                  <span class="cb-sdo-pop-name">${esc(node.name)}</span>
                  ${node.courseCount > 0 ? `<span class="cb-sdo-pop-badge ta-num">${node.courseCount}</span>` : ""}
                </span>
                <span class="cb-sdo-pop-right">${isAct ? sdoSvg("check") : ""}${hasSub ? sdoSvg("chevRight") : ""}</span>
              </button>`;
            }).join("")}
          </div>
          <div class="cb-sdo-pop-sep"></div>
          <button type="button" class="cb-sdo-pop-footer${!selPath ? " is-active" : ""}" data-a="${esc(opts.selectAct)}" data-path="">
            <span class="cb-sdo-pop-main">${sdoSvg("gridAll")}<span>${esc(opts.footerLabel || "Все категории курсов")}</span></span>
            <span class="cb-sdo-pop-right">${!selPath ? sdoSvg("check") : sdoSvg("chevRight")}</span>
          </button>
        </div>`;
      }

      popHTML = `<div class="cb-sdo-popover" id="${esc(idPrefix)}-popover" role="dialog" aria-label="${esc(opts.triggerAriaLabel || "Категории курсов")}">${bodyHTML}</div>`;
    }

    return `<div class="cb-sdo-picker-wrap${opts.fullWidth ? " is-full" : ""}">
      <button type="button" class="cb-sdo-trigger${selPath ? " has-selection" : ""}" id="${esc(idPrefix)}-btn" data-a="${esc(opts.toggleAct)}" aria-expanded="${!!opts.isOpen}" aria-haspopup="dialog" aria-label="${esc(opts.triggerAriaLabel || "Категории курсов")}">
        <span class="cb-sdo-trig-txt">
          <span class="cb-sdo-trig-name">${esc(trigTitle)}</span>
          ${trigSub ? `<span class="cb-sdo-trig-sub">${esc(trigSub)}</span>` : ""}
        </span>
        <span class="cb-sdo-trig-chev">${sdoSvg("chevDown")}</span>
      </button>
      ${popHTML}
    </div>`;
  }

  const COURSE_CATEGORIES = [
    { id: "all", label: "Все" },
    { id: "exam", label: "ЕГЭ / ОГЭ" },
    { id: "it", label: "IT и анализ данных" },
    { id: "uni", label: "ВУЗ и СДО" },
    { id: "creative", label: "Творчество и вокал" },
    { id: "lang", label: "Языки" },
    { id: "sport", label: "Спорт" },
    { id: "skills", label: "Обучение и навыки" }
  ];

  const COURSE_DIR_CORE = [
    { id: "data-analysis", short: "Анализ данных", name: "Анализ данных и BI", category: "IT и диджитал", keywords: ["анализ данных", "аналитика", "витрин", "sql join"] },
    { id: "databases", short: "Базы данных", name: "Базы данных и SQL", category: "IT и диджитал", keywords: ["базы данных", "sql", "реляцион", "схем"] }
  ];

  const COURSE_DIR_FALLBACK = [
    { id: "prog", short: "Программирование", name: "Программирование и Python", category: "IT и диджитал", keywords: ["python", "код", "алгоритм"] },
    { id: "math", short: "Математика", name: "Математика", category: "Школа и экзамены", keywords: ["математика", "егэ", "огэ", "алгебра"] },
    { id: "rus", short: "Русский язык", name: "Русский язык", category: "Школа и экзамены", keywords: ["русский", "сочинение", "орфография"] },
    { id: "inf", short: "Информатика", name: "Информатика", category: "Школа и экзамены", keywords: ["информатика", "кегэ", "егэ"] },
    { id: "bio", short: "Биология", name: "Биология", category: "Школа и экзамены", keywords: ["биология", "генетика", "анатомия"] },
    { id: "chem", short: "Химия", name: "Химия", category: "Школа и экзамены", keywords: ["химия", "органика", "неорганика"] },
    { id: "phys", short: "Физика", name: "Физика", category: "Школа и экзамены", keywords: ["физика", "механика", "оптика"] },
    { id: "eng", short: "Английский", name: "Английский язык", category: "Языки", keywords: ["английский", "ielts", "grammar"] },
    { id: "music", short: "Вокал / Гитара", name: "Вокал, гитара и музыка", category: "Творчество и музыка", keywords: ["вокал", "пение", "гитара", "музыка"] },
    { id: "design", short: "Дизайн UX/UI", name: "UX/UI и Figma", category: "IT и диджитал", keywords: ["дизайн", "ux/ui", "figma"] },
    { id: "piano", short: "Фортепиано", name: "Фортепиано и сольфеджио", category: "Творчество и музыка", keywords: ["фортепиано", "пианино", "сольфеджио"] },
    { id: "art", short: "Рисование", name: "Рисование и скетчинг", category: "Творчество и музыка", keywords: ["рисование", "живопись", "скетчинг"] },
    { id: "judo", short: "Дзюдо", name: "Дзюдо и ОФП", category: "Спорт и движение", keywords: ["дзюдо", "единоборства", "офп"] },
    { id: "chess", short: "Шахматы", name: "Шахматы и логика", category: "Творчество и музыка", keywords: ["шахматы", "логика"] },
    { id: "oratory", short: "Ораторское искусство", name: "Ораторское искусство и риторика", category: "Дети и навыки", keywords: ["оратор", "риторика", "речь"] }
  ];

  function buildCourseDirections() {
    const tutorsSubj = (typeof EGE !== "undefined" && EGE.tutors && Array.isArray(EGE.tutors.SUBJECTS) && EGE.tutors.SUBJECTS.length)
      ? EGE.tutors.SUBJECTS
      : COURSE_DIR_FALLBACK;
    const seen = new Set();
    const out = [];
    for (const item of COURSE_DIR_CORE.concat(tutorsSubj)) {
      if (!item || !item.id || seen.has(item.id)) continue;
      seen.add(item.id);
      out.push(item);
    }
    return out;
  }

  function courseFilterHaystack(c) {
    if (!c) return "";
    return `${c.title || ""} ${resolveCourseCategoryPath(c)} ${c.subject || ""} ${c.description || ""} ${c.inviteCode || ""} ${c.code || ""} ${courseDisplayGroups(c).join(" ")}`.toLowerCase();
  }

  function courseMatchesCategory(c, catId) {
    if (!catId || catId === "all") return true;
    const hay = courseFilterHaystack(c);
    const catPath = resolveCourseCategoryPath(c);
    if (catId === "exam") return /(^|\s|\W)(егэ|огэ|впр|дви|олимпиад|фипи|ким)/i.test(hay);
    if (catId === "it") return /(анализ данных|базы данных|python|sql|информатик|программир|ux\/ui|figma|робототехник|3d|видеомонтаж|ивт|пи-)/i.test(hay);
    if (catId === "uni") return Boolean(c && c.categoryPath) || /(свфу|институт|факультет|бакалавриат|магистратур|специалитет|практик|дисциплин)/i.test(`${hay} ${catPath}`);
    if (catId === "creative") return /(вокал|пение|гитар|фортепиан|музык|рисован|фотограф|творчест|шахмат|дизайн)/i.test(hay);
    if (catId === "lang") return /(английск|китайск|корейск|японск|якутск|саха тыла|язык|hsk|ielts|toefl|topik)/i.test(hay);
    if (catId === "sport") return /(дзюдо|бокс|самбо|плаван|фитнес|йог|растяжк|танц|теннис|бадминтон|спорт)/i.test(hay);
    if (catId === "skills") return /(логопед|начальная школа|оратор|риторик|обучен|навык|педагог|подготовка|речь)/i.test(hay);
    return true;
  }

  function courseMatchesDirection(c, dirId, dirs) {
    if (!dirId || dirId === "all") return true;
    const dir = (dirs || []).find((d) => d.id === dirId);
    if (!dir) return true;
    const hay = courseFilterHaystack(c);
    const tokens = [dir.short, dir.name].concat(Array.isArray(dir.keywords) ? dir.keywords : [])
      .map((x) => String(x || "").trim().toLowerCase())
      .filter((x) => x.length >= 2);
    return tokens.some((tok) => hay.indexOf(tok) !== -1);
  }

  function collectCourseGroups(courses) {
    const out = [];
    const seen = new Set();
    for (const c of (Array.isArray(courses) ? courses : [])) {
      for (const g of courseDisplayGroups(c)) {
        const clean = String(g || "").trim();
        if (!clean || seen.has(clean)) continue;
        seen.add(clean);
        out.push(clean);
      }
    }
    return out;
  }

  function filterCatalogCourses(courses, sdoCtx, dirs) {
    const treeCtx = sdoCtx || buildSdoRuntimeTree(courses);
    const activePath = (state.sdoPath && treeCtx.byPath.has(state.sdoPath)) ? state.sdoPath : "";
    const catId = state.courseCategory || "all";
    const dirId = state.courseDirection || "all";
    const grp = state.courseGroup || "all";
    const q = String(state.courseSearch || "").trim().toLowerCase();
    const fl = state.courseFilter || "all";
    const list = Array.isArray(courses) ? courses : [];
    return list.filter((c) => {
      if (activePath && !q && !courseMatchesSdoPath(c, activePath)) return false;
      if (catId !== "all" && !courseMatchesCategory(c, catId)) return false;
      if (dirId !== "all" && !courseMatchesDirection(c, dirId, dirs)) return false;
      if (grp !== "all" && !courseDisplayGroups(c).includes(grp)) return false;
      const pub = c.isPublished !== false;
      if (fl === "published" && !pub) return false;
      if (fl === "draft" && pub) return false;
      if (q && courseFilterHaystack(c).indexOf(q) === -1) return false;
      return true;
    });
  }

  function courseDirChipHTML(sb, isActive) {
    const label = sb.short || sb.name || "";
    const accent = isActive ? " is-active" : "";
    return `<button type="button" class="chip-btn${isActive ? " on" : ""}${accent}" data-a="ta-course-dir" data-v="${esc(sb.id)}">${esc(label)}</button>`;
  }

  function renderCourseDirPickerList(dirs, curDirId, query) {
    const list = Array.isArray(dirs) ? dirs : [];
    const cleanQ = String(query || "").trim().toLowerCase();
    const filtered = cleanQ
      ? list.filter((d) => `${d.short || ""} ${d.name || ""} ${d.category || ""} ${(d.keywords || []).join(" ")}`.toLowerCase().indexOf(cleanQ) !== -1)
      : list;
    if (!filtered.length) {
      return `<div class="mkt-subj-empty">
        <span class="small muted">По запросу «${esc(query)}» направление не найдено.</span>
        <button type="button" class="chip-btn" data-a="ta-course-dir-q-clear">Показать все направления</button>
      </div>`;
    }
    const groupsOrder = ["IT и диджитал", "Школа и экзамены", "Языки", "Творчество и музыка", "Спорт и движение", "Дети и навыки"];
    const byCat = new Map();
    for (const d of filtered) {
      const cat = d.category || "Другие направления";
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(d);
    }
    const keys = Array.from(byCat.keys()).sort((a, b) => {
      const ia = groupsOrder.indexOf(a);
      const ib = groupsOrder.indexOf(b);
      if (ia !== -1 && ib !== -1) return ia - ib;
      if (ia !== -1) return -1;
      if (ib !== -1) return 1;
      return a.localeCompare(b, "ru");
    });
    return `<div class="mkt-subj-groups">
      ${!cleanQ ? `<div class="chip-rail"><button type="button" class="chip-btn${curDirId === "all" ? " on" : ""}" data-a="ta-course-dir" data-v="all">Все направления</button></div>` : ""}
      ${keys.map((cat) => `<div class="mkt-subj-group">
        <div class="mkt-subj-group-title">${esc(cat)}</div>
        <div class="chip-rail">${byCat.get(cat).map((d) => courseDirChipHTML(d, curDirId === d.id)).join("")}</div>
      </div>`).join("")}
    </div>`;
  }

  function renderCourseFilterModalHTML(courses, sdoCtx, dirs, groupsList, filteredCount) {
    if (!state.courseFilterOpen) return "";
    const curCat = state.courseCategory || "all";
    const curDir = state.courseDirection || "all";
    const curStatus = state.courseFilter || "all";
    const curGroup = state.courseGroup || "all";
    const activePath = (state.sdoPath && sdoCtx.byPath.has(state.sdoPath)) ? state.sdoPath : "";
    const TOP_COURSE_DIR_IDS = ["data-analysis", "databases", "prog", "math", "rus", "inf", "bio", "eng", "music", "design", "phys", "judo"];
    const previewDirs = [];
    for (const tid of TOP_COURSE_DIR_IDS) {
      const hit = dirs.find((d) => d.id === tid);
      if (hit) previewDirs.push(hit);
    }
    for (const d of dirs) {
      if (previewDirs.length >= 12) break;
      if (!previewDirs.some((p) => p.id === d.id)) previewDirs.push(d);
    }
    if (curDir !== "all" && !previewDirs.some((d) => d.id === curDir)) {
      const activeObj = dirs.find((d) => d.id === curDir);
      if (activeObj) previewDirs[previewDirs.length - 1] = activeObj;
    }
    const hiddenDirCount = Math.max(0, dirs.length - previewDirs.length);
    const isExpanded = !!state.courseDirExpanded;
    const totalWord = ruPlur(filteredCount, "курс", "курса", "курсов");
    const pubCnt = courses.filter((c) => c.isPublished !== false).length;
    const draftCnt = courses.length - pubCnt;

    const dirSectionHTML = isExpanded
      ? `<div class="stack" style="gap:10px">
          <div class="row between mkt-subj-head">
            <span class="small muted">Предмет и направление · <b class="ta-num">${dirs.length}</b></span>
            <button type="button" class="link-btn small" data-a="ta-course-dir-more">Свернуть</button>
          </div>
          <div class="hh-search-box mkt-subj-finder">
            <span class="hh-search-ico">${uiIcon("search")}</span>
            <input class="hh-search-input" id="cb-flt-dir-q" data-ta-input="courseDirSearch" type="search" autocomplete="off" spellcheck="false" value="${esc(state.courseDirQ || "")}" placeholder="Найти предмет или направление…">
            <button type="button" class="search-clear" id="cb-flt-dir-q-clear" data-a="ta-course-dir-q-clear" aria-label="Очистить поиск направления"${state.courseDirQ ? "" : ' hidden aria-hidden="true"'}>${GHOST_CLOSE_SVG}</button>
          </div>
          <div id="cb-flt-dir-list">${renderCourseDirPickerList(dirs, curDir, state.courseDirQ || "")}</div>
        </div>`
      : `<div class="stack" style="gap:8px">
          <div class="row between mkt-subj-head">
            <span class="small muted">Предмет и направление</span>
            ${hiddenDirCount > 0 ? `<span class="small muted ta-num">${dirs.length} направлений</span>` : ""}
          </div>
          <div class="chip-rail">
            <button type="button" class="chip-btn${curDir === "all" ? " on" : ""}" data-a="ta-course-dir" data-v="all">Все</button>
            ${previewDirs.map((d) => courseDirChipHTML(d, curDir === d.id)).join("")}
            ${hiddenDirCount > 0 ? `<button type="button" class="chip-btn mkt-subj-more-btn" data-a="ta-course-dir-more">Подробнее (+${hiddenDirCount})</button>` : ""}
          </div>
        </div>`;

    const sdoPickerHTML = renderSdoCascadingPickerHTML({
      idPrefix: "cb-sdo-cat",
      courses,
      sdoCtx,
      selectedPath: activePath,
      isOpen: !!state.sdoMenuOpen,
      browsePath: state.sdoMenuBrowsePath,
      slideDir: state.sdoSlideDir,
      toggleAct: "ta-sdo-menu-toggle",
      enterAct: "ta-sdo-menu-enter",
      backAct: "ta-sdo-menu-back",
      selectAct: "ta-sdo-select",
      coursePickAct: "ta-sdo-course-pick",
      emptyTitle: "Выбрать институт / курс СДО",
      emptySub: `Все (${courses.length})`,
      footerLabel: "Все категории СДО СВФУ",
      allowAllInBranch: true,
      allowCourseLeaves: true,
      fullWidth: true,
      triggerAriaLabel: "Выбор категории курса СДО СВФУ"
    });

    return `<div class="modal-back is-sheet-back is-filter-back" role="dialog" aria-modal="true" aria-labelledby="cb-filter-modal-title">
      <div class="modal-card sheet-modal is-fullscreen-sheet is-filter-drawer" data-sheet-kind="course-filter">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="ta-course-filter-close" aria-label="Свернуть фильтры">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head is-filter-head">
          <b id="cb-filter-modal-title">Фильтры курсов</b>
          <button type="button" class="icon-btn sm filter-close-btn" data-a="ta-course-filter-close" aria-label="Закрыть фильтры">${GHOST_CLOSE_SVG}</button>
        </div>
        <div class="sheet-body">
          <div class="hh-search-box">
            <span class="hh-search-ico">${uiIcon("search")}</span>
            <input class="hh-search-input" id="cb-course-search-modal" data-ta-input="courseSearch" type="search" autocomplete="off" spellcheck="false" value="${esc(state.courseSearch || "")}" placeholder="ЕГЭ, анализ данных, вокал, Python, группа…">
            ${state.courseSearch ? `<button type="button" class="search-clear" data-a="ta-course-search-clear" aria-label="Очистить">${GHOST_CLOSE_SVG}</button>` : ""}
          </div>
          <div class="stack" style="gap:8px">
            <div class="small muted">Категория</div>
            <div class="chip-rail">
              ${COURSE_CATEGORIES.map((cat) => `<button type="button" class="chip-btn${curCat === cat.id ? " on" : ""}" data-a="ta-course-cat" data-v="${esc(cat.id)}">${esc(cat.label)}</button>`).join("")}
            </div>
          </div>
          ${dirSectionHTML}
          <div class="stack" style="gap:8px">
            <div class="small muted">Статус курса</div>
            <div class="chip-rail">
              <button type="button" class="chip-btn${curStatus === "all" ? " on" : ""}" data-a="ta-course-filter" data-filter="all">Все (${courses.length})</button>
              <button type="button" class="chip-btn${curStatus === "published" ? " on" : ""}" data-a="ta-course-filter" data-filter="published">Опубликованные (${pubCnt})</button>
              <button type="button" class="chip-btn${curStatus === "draft" ? " on" : ""}" data-a="ta-course-filter" data-filter="draft">Черновики (${draftCnt})</button>
            </div>
          </div>
          ${groupsList.length ? `<div class="stack" style="gap:8px">
            <div class="small muted">Учебная группа</div>
            <div class="chip-rail">
              <button type="button" class="chip-btn${curGroup === "all" ? " on" : ""}" data-a="ta-course-group" data-v="all">Все группы</button>
              ${groupsList.map((g) => `<button type="button" class="chip-btn${curGroup === g ? " on" : ""}" data-a="ta-course-group" data-v="${esc(g)}">${esc(g)}</button>`).join("")}
            </div>
          </div>` : ""}
          <div class="stack" style="gap:8px">
            <div class="small muted">ВУЗ и структура СДО СВФУ</div>
            ${sdoPickerHTML}
          </div>
        </div>
        <div class="sheet-foot filter-sheet-foot">
          <button type="button" class="btn ghost filter-reset-btn" data-a="ta-course-filter-reset">Сбросить</button>
          <button type="button" class="btn filter-apply-btn" id="cb-filter-submit-btn" data-a="ta-course-filter-close">Показать ${filteredCount} ${totalWord}</button>
        </div>
      </div>
    </div>`;
  }

  function renderCourseGridHTML(courses, sdoCtx) {
    const treeCtx = sdoCtx || buildSdoRuntimeTree(courses);
    const dirs = buildCourseDirections();
    const activePath = (state.sdoPath && treeCtx.byPath.has(state.sdoPath)) ? state.sdoPath : "";
    const q = String(state.courseSearch || "").trim().toLowerCase();
    const fl = state.courseFilter || "all";
    const hasFilter = Boolean(
      activePath ||
      q ||
      fl !== "all" ||
      (state.courseCategory && state.courseCategory !== "all") ||
      (state.courseDirection && state.courseDirection !== "all") ||
      (state.courseGroup && state.courseGroup !== "all")
    );
    const filtered = filterCatalogCourses(courses, treeCtx, dirs);

    if (!filtered.length) {
      if (activePath && !hasFilter) {
        const catName = (treeCtx.byPath.get(activePath) && treeCtx.byPath.get(activePath).name) || activePath;
        return `<div class="cb-sdo-empty">
          <div class="stack" style="gap:4px">
            <b>В категории «${esc(catName)}» пока нет курсов</b>
            <span class="small muted">Выберите другую категорию или создайте курс прямо в этом разделе СДО СВФУ.</span>
          </div>
          <button type="button" class="btn primary sm" data-a="ta-course-form-toggle">+ Создать курс в этой категории</button>
        </div>`;
      }
      return `<div class="cb-sdo-empty">
        <span class="small muted">По выбранным фильтрам курсы не найдены.</span>
        ${hasFilter ? `<button type="button" class="btn soft sm" data-a="ta-course-filter-reset">Сбросить фильтры</button>` : ""}
      </div>`;
    }

    const copySvg = `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>`;
    const isStudent = isStudentSiteRole();

    return `<div class="cb-sdo-courses">${filtered.map((c) => {
      const stepsCnt = (c.templateSteps || []).length;
      const hier = normalizeCourseHierarchy(c.templateSteps || []);
      const modsCnt = hier.modules.length;
      const topicsCnt = hier.topics.length;
      const groups = courseDisplayGroups(c);
      const isPub = c.isPublished !== false;
      const toneCls = courseToneClass(c);
      const unifiedCode = c.inviteCode || c.code || "";
      const catPath = resolveCourseCategoryPath(c);
      const infoOpen = state.sdoInfoOpenId === c.id;
      return `<article class="cb-sdo-row ${toneCls}${infoOpen ? " is-info-open" : ""}">
        <div class="cb-sdo-row-main">
          <div class="cb-sdo-row-left">
            <span class="cb-sdo-course-ico" aria-hidden="true">${sdoSvg("courseNodes")}</span>
            <div class="cb-sdo-row-text">
              <div class="cb-sdo-row-titleline">
                <button type="button" class="cb-sdo-course-link" data-a="ta-course-select" data-id="${esc(c.id)}">${esc(c.title)}</button>
                ${!isStudent ? `<span class="cb-status-dot${isPub ? " is-pub" : ""}">${isPub ? "Опубликован" : "Черновик"}</span>` : ""}
              </div>
              <div class="cb-sdo-row-meta">
                <span class="small muted ta-num">${modsCnt} ${ruPlur(modsCnt, "модуль", "модуля", "модулей")} · ${topicsCnt} ${ruPlur(topicsCnt, "тема", "темы", "тем")} · ${stepsCnt} ${ruPlur(stepsCnt, "шаг", "шага", "шагов")}</span>
                ${groups.map((g) => `<span class="cb-mini-chip">${esc(g)}</span>`).join("")}
                ${!activePath ? `<span class="cb-sdo-path-inline">${esc(catPath)}</span>` : ""}
              </div>
            </div>
          </div>
          <div class="cb-sdo-row-actions">
            ${(!isStudent && unifiedCode) ? `<button type="button" class="cb-code-copy" data-a="ta-copy-invite" data-code="${esc(unifiedCode)}" title="Скопировать код курса">${copySvg}<span>Код: <b class="ta-num">${esc(unifiedCode)}</b></span></button>` : ""}
            <button type="button" class="btn soft sm" data-a="ta-course-select" data-id="${esc(c.id)}">Открыть →</button>
            <button type="button" class="cb-sdo-info-btn${infoOpen ? " is-on" : ""}" data-a="ta-sdo-info-toggle" data-id="${esc(c.id)}" aria-expanded="${infoOpen}" aria-label="Сведения о курсе" title="Сведения о курсе">${sdoSvg("info")}</button>
          </div>
        </div>
        ${infoOpen ? `<div class="cb-sdo-row-info">
          <p class="cb-sdo-info-desc">${esc(c.description || "Курс без описания — откройте курс, чтобы добавить модули и задания.")}</p>
          <div class="cb-sdo-info-meta">
            <span>Категория: <button type="button" class="cb-sdo-info-cat-link" data-a="ta-sdo-select" data-path="${esc(catPath)}">${esc(catPath)}</button></span>
            <span>Группы: <b>${esc(groups.join(", ") || "по коду приглашения")}</b></span>
          </div>
        </div>` : ""}
      </article>`;
    }).join("")}</div>`;
  }

  let _sdoCrumbsRaf = 0;
  let _sdoCrumbsListenersBound = false;

  function closeAllSdoCrumbPops(exceptWrap) {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    const wraps = document.querySelectorAll(".cb-sdo-crumbs-wrap");
    for (let i = 0; i < wraps.length; i++) {
      const wrap = wraps[i];
      if (exceptWrap && wrap === exceptWrap) continue;
      const pop = wrap.querySelector('[data-crumb-pop="1"]');
      const dots = wrap.querySelector('[data-a="ta-sdo-crumb-expand"]');
      if (pop) pop.hidden = true;
      if (dots && typeof dots.setAttribute === "function") dots.setAttribute("aria-expanded", "false");
    }
  }

  function fitSdoCrumbsEl(nav) {
    if (!nav || typeof nav.querySelectorAll !== "function") return;
    const clientW = Number(nav.clientWidth || 0);
    if (clientW <= 0) return;

    const mids = Array.from(nav.querySelectorAll('[data-crumb-mid="1"]') || []);
    const ellipsis = typeof nav.querySelector === "function" ? nav.querySelector('[data-crumb-ellipsis="1"]') : null;
    if (!mids.length || !ellipsis) return;

    if (nav.parentNode && typeof nav.parentNode.querySelector === "function") {
      const pop = nav.parentNode.querySelector('[data-crumb-pop="1"]');
      if (pop) pop.hidden = true;
    }

    for (let i = 0; i < mids.length; i++) mids[i].hidden = false;
    ellipsis.hidden = true;
    if (nav.classList && typeof nav.classList.add === "function") nav.classList.add("is-measuring");

    if (Number(nav.scrollWidth || 0) <= clientW + 1) {
      if (nav.classList && typeof nav.classList.remove === "function") nav.classList.remove("is-measuring");
      return;
    }

    const c = mids.length <= 1
      ? 0
      : (mids.length === 2 ? 1 : Math.floor((mids.length - 1) / 2));
    let hideStart = c;
    let hideEnd = c;

    mids[c].hidden = true;
    if (typeof nav.insertBefore === "function") {
      nav.insertBefore(ellipsis, mids[hideStart]);
    }
    ellipsis.hidden = false;

    while (Number(nav.scrollWidth || 0) > clientW + 1 && (hideStart > 0 || hideEnd < mids.length - 1)) {
      const nextRight = hideEnd < mids.length - 1 ? mids[hideEnd + 1] : null;
      const canExpandRightCat = Boolean(
        nextRight && nextRight.dataset && nextRight.dataset.crumbRole !== "course"
      );
      if (canExpandRightCat) {
        hideEnd++;
        mids[hideEnd].hidden = true;
      } else if (hideStart > 0) {
        hideStart--;
        mids[hideStart].hidden = true;
        if (typeof nav.insertBefore === "function") {
          nav.insertBefore(ellipsis, mids[hideStart]);
        }
      } else if (hideEnd < mids.length - 1) {
        hideEnd++;
        mids[hideEnd].hidden = true;
      } else {
        break;
      }
    }

    const hiddenLabels = mids
      .slice(hideStart, hideEnd + 1)
      .map((el) => (el.dataset && el.dataset.crumbLabel) || "")
      .filter(Boolean);
    const dotsBtn = typeof ellipsis.querySelector === "function"
      ? ellipsis.querySelector(".cb-sdo-crumb-dots")
      : null;
    if (dotsBtn) {
      dotsBtn.title = hiddenLabels.join(" › ");
      if (typeof dotsBtn.setAttribute === "function") {
        dotsBtn.setAttribute("aria-label", "Скрытые разделы: " + hiddenLabels.join(" / "));
        dotsBtn.setAttribute("aria-expanded", "false");
      }
    }

    if (nav.classList && typeof nav.classList.remove === "function") nav.classList.remove("is-measuring");
  }

  function fitAllSdoCrumbs() {
    if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return;
    const navs = document.querySelectorAll('[data-sdo-crumbs="1"]');
    for (let i = 0; i < navs.length; i++) fitSdoCrumbsEl(navs[i]);
  }

  function bindSdoCrumbsListeners() {
    if (_sdoCrumbsListenersBound) return;
    _sdoCrumbsListenersBound = true;
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("resize", scheduleFitSdoCrumbs);
    }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("click", (ev) => {
        const tgt = ev && ev.target;
        const wrap = tgt && typeof tgt.closest === "function" ? tgt.closest(".cb-sdo-crumbs-wrap") : null;
        if (!wrap) {
          closeAllSdoCrumbPops(null);
          return;
        }
        if (tgt && typeof tgt.closest === "function" && tgt.closest(".cb-sdo-crumb-pop-item")) {
          closeAllSdoCrumbPops(null);
        }
      });
    }
  }

  function scheduleFitSdoCrumbs() {
    if (typeof document === "undefined") return;
    bindSdoCrumbsListeners();
    if (typeof requestAnimationFrame === "function") {
      if (_sdoCrumbsRaf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(_sdoCrumbsRaf);
      _sdoCrumbsRaf = requestAnimationFrame(() => {
        _sdoCrumbsRaf = 0;
        fitAllSdoCrumbs();
      });
    } else if (typeof setTimeout === "function") {
      setTimeout(fitAllSdoCrumbs, 0);
    }
  }

  function renderSdoCrumbsHTML(pathStr, opts) {
    opts = opts || {};
    const parts = normalizeSdoCategoryPath(pathStr).split(" / ").filter(Boolean);
    const courseTitle = String(opts.courseTitle || "").trim();
    const topicTitle = String(opts.topicTitle || "").trim();
    const navAct = String(opts.navAct || "ta-sdo-select");
    if (!parts.length && !courseTitle) return "";

    const items = [{ label: "Курсы", act: navAct, path: "", isCur: false, role: "head" }];
    for (let idx = 0; idx < parts.length; idx++) {
      const seg = parts[idx];
      items.push({
        label: seg,
        act: navAct,
        path: parts.slice(0, idx + 1).join(" / "),
        isCur: !courseTitle && idx === parts.length - 1,
        role: "cat"
      });
    }
    if (courseTitle) {
      items.push({
        label: courseTitle,
        act: topicTitle ? "ta-topic-close" : "",
        path: "",
        isCur: !topicTitle,
        role: "course"
      });
    }
    if (topicTitle) {
      items.push({
        label: topicTitle,
        act: "",
        path: "",
        isCur: true,
        role: "topic"
      });
    }

    const ellipsisHTML = items.length > 2
      ? `<span class="cb-sdo-crumb-item cb-sdo-crumb-ellipsis" data-crumb-ellipsis="1" hidden>
          <span class="cb-sdo-crumb-sep" aria-hidden="true">${sdoSvg("chevRight")}</span>
          <button type="button" class="cb-sdo-crumb-dots" data-a="ta-sdo-crumb-expand" title="Показать скрытые разделы" aria-label="Показать скрытые разделы" aria-expanded="false">…</button>
        </span>`
      : "";

    const itemsHTML = items.map((it, idx) => {
      const isMid = idx > 0 && idx < items.length - 1;
      const isTail = idx === items.length - 1;
      const midAttrs = isMid
        ? ` data-crumb-mid="1" data-crumb-label="${esc(it.label)}" data-crumb-act="${esc(it.act)}" data-crumb-path="${esc(it.path)}"`
        : "";
      const ctrlHTML = it.isCur
        ? `<span class="cb-sdo-crumb-cur" title="${esc(it.label)}">${esc(it.label)}</span>`
        : `<button type="button" class="cb-sdo-crumb-link" data-a="${esc(it.act)}"${it.act === "ta-topic-close" ? "" : ` data-path="${esc(it.path)}"`} title="${esc(it.label)}">${esc(it.label)}</button>`;
      return `<span class="cb-sdo-crumb-item${isTail ? " is-tail" : ""}" data-crumb-role="${esc(it.role)}"${midAttrs}>
        <span class="cb-sdo-crumb-sep" aria-hidden="true">${sdoSvg("chevRight")}</span>
        ${ctrlHTML}
      </span>`;
    }).join("");

    scheduleFitSdoCrumbs();

    return `<div class="cb-sdo-crumbs-wrap">
      <nav class="cb-sdo-crumbs" data-sdo-crumbs="1" aria-label="Навигация по категориям курсов">
        <button type="button" class="cb-sdo-crumb-home" data-a="${esc(navAct)}" data-path="" title="Все категории" aria-label="Все категории">${sdoSvg("home")}</button>
        ${itemsHTML}
        ${ellipsisHTML}
      </nav>
      <div class="cb-sdo-crumb-pop" data-crumb-pop="1" hidden></div>
    </div>`;
  }

  function renderCourseCatalogHTML(rawCourses) {
    const isStudent = isStudentSiteRole();
    const courses = isStudent ? (rawCourses || []).filter((c) => c && c.isPublished !== false) : (rawCourses || []);
    const sdoCtx = buildSdoRuntimeTree(courses);
    const dirs = buildCourseDirections();
    const groupsList = collectCourseGroups(courses);
    const activePath = (state.sdoPath && sdoCtx.byPath.has(state.sdoPath)) ? state.sdoPath : "";
    const curCat = state.courseCategory || "all";
    const curDir = state.courseDirection || "all";
    const curGroup = state.courseGroup || "all";
    const fl = isStudent ? "all" : (state.courseFilter || "all");
    const filteredList = filterCatalogCourses(courses, sdoCtx, dirs);
    const pubCount = courses.filter((c) => c.isPublished !== false).length;
    const draftCount = courses.length - pubCount;
    const searchIconSvg = uiIcon("search");
    const authed = state.authenticated || !!currentCtxUser();

    const crumbsHTML = activePath ? renderSdoCrumbsHTML(activePath, { navAct: "ta-sdo-select" }) : "";

    const activeChips = [];
    if (curCat !== "all") {
      const catObj = COURSE_CATEGORIES.find((x) => x.id === curCat);
      if (catObj) activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-course-cat" data-v="all">${esc(catObj.label)} ×</button>`);
    }
    if (curDir !== "all") {
      const dirObj = dirs.find((x) => x.id === curDir);
      if (dirObj) activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-course-dir" data-v="all">${esc(dirObj.short || dirObj.name)} ×</button>`);
    }
    if (curGroup !== "all") {
      activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-course-group" data-v="all">${esc(curGroup)} ×</button>`);
    }
    if (!isStudent && fl === "published") {
      activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-course-filter" data-filter="all">Опубликованные (${pubCount}) ×</button>`);
    } else if (!isStudent && fl === "draft") {
      activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-course-filter" data-filter="all">Черновики (${draftCount}) ×</button>`);
    }
    if (activePath) {
      const sdoParts = activePath.split(" / ").filter(Boolean);
      activeChips.push(`<button type="button" class="chip-btn on" data-a="ta-sdo-select" data-path="">${esc(sdoParts[sdoParts.length - 1] || activePath)} ×</button>`);
    }

    const fCount = (curCat !== "all" ? 1 : 0) + (curDir !== "all" ? 1 : 0) + (curGroup !== "all" ? 1 : 0) + (fl !== "all" ? 1 : 0) + (activePath ? 1 : 0);

    const toolbarHTML = `<div class="cb-filter-stack">
      <div class="hh-search-box">
        <span class="hh-search-ico">${searchIconSvg}</span>
        <input class="hh-search-input" id="cb-course-search" type="search" autocomplete="off" data-ta-input="courseSearch" value="${esc(state.courseSearch || "")}" placeholder="Поиск курса: ЕГЭ, анализ данных, вокал, Python, группа…">
        ${state.courseSearch ? `<button type="button" class="search-clear" data-a="ta-course-search-clear" aria-label="Очистить поиск">${GHOST_CLOSE_SVG}</button>` : ""}
      </div>
      <div class="chip-rail swipe is-single-row" id="cb-quick-rail" role="group" aria-label="Быстрые фильтры курсов">
        <button type="button" class="chip-btn mkt-filter-trigger${fCount ? " on" : ""}" id="cb-filter-open-btn" data-a="ta-course-filter-open">${uiIcon("sliders")}<span>Фильтры</span>${fCount ? `<span class="mkt-flt-badge num">${fCount}</span>` : ""}</button>
        ${activeChips.join("")}
        ${fCount >= 2 ? `<button type="button" class="chip-btn mkt-reset-inline" data-a="ta-course-filter-reset">Сбросить</button>` : ""}
        ${!isStudent && fl !== "published" ? `<button type="button" class="chip-btn" data-a="ta-course-filter" data-filter="published">Опубликованные (${pubCount})</button>` : ""}
        ${!isStudent && fl !== "draft" ? `<button type="button" class="chip-btn" data-a="ta-course-filter" data-filter="draft">Черновики (${draftCount})</button>` : ""}
      </div>
    </div>`;

    const hasAnyCatalogFilter = Boolean(fCount > 0 || String(state.courseSearch || "").trim());
    const bodyHTML = (!courses.length && !hasAnyCatalogFilter)
      ? `<div class="cb-empty-studio">
          <div class="stack" style="gap:4px">
            <b>Создайте свой первый курс</b>
            <span class="small muted">Подойдёт для любого предмета: программирования, языков, математики, вокала или вузовских дисциплин.</span>
          </div>
          <div class="cb-onboard-steps">
            <div class="cb-onboard-step"><span>1</span><div><b>Соберите модули</b><div class="small muted">Разделите курс на модули и понятные темы для учеников.</div></div></div>
            <div class="cb-onboard-step"><span>2</span><div><b>Наполните шагами</b><div class="small muted">Теория с блоками «Запомните сразу», тесты и практика.</div></div></div>
            <div class="cb-onboard-step"><span>3</span><div><b>Поделитесь кодом</b><div class="small muted">Ученики подключатся по инвайт-коду или через группы.</div></div></div>
          </div>
          <div class="row" style="gap:8px;flex-wrap:wrap">
            <button type="button" class="btn primary" data-a="ta-course-form-toggle">+ Создать первый курс</button>
            ${authed ? `<button type="button" class="btn soft" data-a="ta-workspace-starter">Создать пример курса</button>` : ""}
          </div>
        </div>`
      : `${toolbarHTML}
        ${crumbsHTML}
        <div class="cb-sdo-courses-wrap" id="cb-course-grid">${renderCourseGridHTML(courses, sdoCtx)}</div>`;

    const filterModalHTML = renderCourseFilterModalHTML(courses, sdoCtx, dirs, groupsList, filteredList.length);
    const catalogSub = isStudent
      ? "Проходите интерактивные курсы по ЕГЭ и ОГЭ, IT, анализу данных и другим направлениям."
      : "Создавайте и фильтруйте курсы по любым направлениям: ЕГЭ и ОГЭ, IT и анализ данных, вокал, языки и вузовские дисциплины.";

    return `<section class="cb-shell" id="ta-course-builder" aria-label="Курсы">
      <header class="cb-topbar">
        <div class="stack" style="gap:4px;min-width:0">
          <div class="cb-topbar-title">
            <h1>Курсы</h1>
            <span class="cb-count-pill">${courses.length ? `${courses.length} ${ruPlur(courses.length, "курс", "курса", "курсов")}` : "Пока пусто"}</span>
          </div>
          <span class="small muted">${catalogSub}</span>
        </div>
        ${!isStudent ? `<button type="button" class="btn primary sm" data-a="ta-course-form-toggle">+ Новый курс</button>` : ""}
      </header>
      ${bodyHTML}
      ${filterModalHTML}
    </section>`;
  }

  const GHOST_PLUS_SVG = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>`;
  const GHOST_CLOSE_SVG = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>`;
  const GHOST_CHECK_SVG = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5 9.5 17 19 7"/></svg>`;

  function renderSyllabusModulesListHTML(courseObj, hier, isStudentPreview) {
    const q = "";
    const collapsedMods = state.collapsedMods || {};
    const mods = hier.modules || [];
    const nextModNum = mods.length + 1;

    const blocks = mods.map((mod) => {
      const visibleTopics = mod.topics || [];
      if (!visibleTopics.length) return "";
      const isCollapsed = !q && !!collapsedMods[mod.id];
      const isEditingMod = !isStudentPreview && state.editingModId === mod.id;
      const isModJustCreated = state.justAddedModId === mod.id;
      const isModHidden = !isStudentPreview && Boolean(mod.hidden);

      const ghostTopicRow = (!isStudentPreview && !q)
        ? `<div class="cb-topic-row-wrap cb-ghost-topic-wrap">
            <div class="cb-topic-row-line cb-ghost-topic-line">
              <span class="cb-topic-drag-grip cb-ghost-spacer" aria-hidden="true"></span>
              <button type="button" class="crs-trow cb-ghost-topic" data-a="ta-topic-add" data-mod="${esc(mod.id)}" title="Добавить новую тему" aria-label="Добавить новую тему">
                <span class="crs-trow-title cb-ghost-title">Новая тема</span>
                <span class="crs-trow-right">
                  <span class="cb-ghost-plus-btn" aria-hidden="true">${GHOST_PLUS_SVG}</span>
                </span>
              </button>
              <span class="cb-topic-acts cb-ghost-acts-spacer" aria-hidden="true"></span>
            </div>
          </div>`
        : "";

      const rowsHtml = isCollapsed
        ? ""
        : `<div class="crs-mod-list">${visibleTopics.map((t) => {
            const isTopicNew = state.justAddedTopicId === t.id;
            const isEditingTopic = !isStudentPreview && state.editingTopicId === t.id;
            const isTopicHidden = !isStudentPreview && Boolean(t.hidden);
            const tDone = isStudentPreview
              ? (t.steps || []).filter((ref) => isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx)).length
              : 0;
            const tCompleted = isStudentPreview && t.steps.length > 0 && tDone >= t.steps.length;
            const draftTitle = state.topicEditDraft && typeof state.topicEditDraft.title === "string" ? state.topicEditDraft.title : (t.title || "");
            const topicRowMainHTML = isEditingTopic
              ? `<div class="crs-trow is-inline-editing">
                  <input type="text" class="cb-inline-title-inp" id="cb-inline-topic-title" data-ta-input="inlineTopicTitle" value="${esc(draftTitle)}" placeholder="Название темы" aria-label="Название темы">
                  <span class="crs-trow-right">
                    <span class="crs-trow-prog tabular-nums">${t.steps.length} ${ruPlur(t.steps.length, "шаг", "шага", "шагов")}</span>
                  </span>
                </div>`
              : `<button type="button" class="crs-trow${isTopicNew ? " is-just-created" : ""}${tCompleted ? " is-done" : ""}" data-a="ta-topic-open" data-topic-id="${esc(t.id)}">
                  <span class="crs-trow-title${t.title ? "" : " is-placeholder"}">${esc(t.title || "Без названия")}</span>
                  <span class="crs-trow-right">
                    ${isTopicHidden ? `<span class="cb-hidden-pill">${uiIcon("eyeOff")}<span>Скрыта</span></span>` : ""}
                    <span class="crs-trow-prog tabular-nums">${isStudentPreview ? `${tDone}/${t.steps.length}` : `${t.steps.length} ${ruPlur(t.steps.length, "шаг", "шага", "шагов")}`}</span>
                    ${uiIcon("arrow")}
                  </span>
                </button>`;
            const isTopicPptxBusy = state.pptxExportBusyKey === `topic:${t.id}`;
            const topicVisTip = t.hidden
              ? "Показать тему участникам"
              : (mod.hidden ? "Скрыть тему отдельно (весь модуль сейчас скрыт)" : "Скрыть тему от участников");
            const topicVisLabel = t.hidden ? "Показать тему участникам" : "Скрыть тему от участников";
            const topicActsHTML = !isStudentPreview
              ? `<div class="cb-topic-acts">
                  ${isEditingTopic
                    ? `<button type="button" class="btn primary sm cb-topic-act-btn cb-inline-save-btn" data-a="ta-topic-edit-save" data-topic-id="${esc(t.id)}" title="Сохранить" aria-label="Сохранить">${GHOST_CHECK_SVG}</button>
                       <button type="button" class="btn ghost sm cb-topic-act-btn" data-a="ta-topic-edit-open" data-topic-id="" title="Отмена" aria-label="Отмена">${GHOST_CLOSE_SVG}</button>`
                    : `<button type="button" class="btn ghost sm cb-topic-act-btn cb-vis-btn${t.hidden ? " is-hidden" : ""}" data-a="ta-topic-toggle-hide" data-topic-id="${esc(t.id)}" aria-pressed="${t.hidden ? "true" : "false"}" data-cb-tip="${topicVisTip}" title="${topicVisLabel}" aria-label="${topicVisLabel}">${uiIcon(t.hidden ? "eyeOff" : "eye")}</button>
                       <button type="button" class="btn ghost sm cb-topic-act-btn cb-pptx-btn${isTopicPptxBusy ? " is-busy" : ""}" data-a="ta-topic-export-pptx" data-topic-id="${esc(t.id)}" data-cb-tip="Скачать презентацию темы (.pptx)" title="Презентация темы (.pptx)" aria-label="Скачать презентацию темы"${isTopicPptxBusy ? " disabled" : ""}>${uiIcon("slides")}</button>
                       <button type="button" class="btn ghost sm cb-topic-act-btn" data-a="ta-topic-edit-open" data-topic-id="${esc(t.id)}" title="Редактировать название темы" aria-label="Редактировать название темы">${uiIcon("pencil")}</button>
                       <button type="button" class="btn ghost sm cb-topic-act-btn cb-mod-del-btn" data-a="ta-topic-delete" data-topic-id="${esc(t.id)}" title="Удалить тему" aria-label="Удалить тему">${GHOST_CLOSE_SVG}</button>`}
                </div>`
              : "";
            return `<div class="cb-topic-row-wrap${isEditingTopic ? " is-editing" : ""}${isTopicHidden ? " is-hidden-student" : ""}" data-topic-drag-id="${esc(t.id)}" data-topic-mod-id="${esc(mod.id)}">
              <div class="cb-topic-row-line">
                ${(!isStudentPreview && !q) ? `<span class="cb-topic-drag-grip" data-topic-grip="${esc(t.id)}" data-tip="Потяните, чтобы переставить тему" title="Перетащить тему" aria-label="Перетащить тему">${uiIcon("grip4")}</span>` : ""}
                ${topicRowMainHTML}
                ${topicActsHTML}
              </div>
            </div>`;
          }).join("")}${ghostTopicRow}</div>`;

      const modHeadMainHTML = isEditingMod
        ? `<div class="crs-mod-head is-inline-editing">
            <span class="crs-mod-left cb-inline-mod-left">
              <span class="cb-inline-mod-row">
                <span class="crs-mod-title cb-inline-mod-prefix">Модуль ${esc(String(mod.number))} ·</span>
                <input type="text" class="cb-inline-mod-title-inp" id="cb-inline-mod-title" data-ta-input="modTitle" value="${esc((state.modEditDraft && state.modEditDraft.title) || "")}" placeholder="Название модуля" aria-label="Название модуля">
              </span>
              <input type="text" class="cb-inline-mod-sub-inp" id="cb-inline-mod-sub" data-ta-input="modSubtitle" value="${esc((state.modEditDraft && state.modEditDraft.subtitle) || "")}" placeholder="Подзаголовок (необязательно)" aria-label="Подзаголовок модуля">
            </span>
            <span class="crs-mod-right">
              <span class="crs-prog-txt tabular-nums">${mod.topics.length} ${ruPlur(mod.topics.length, "тема", "темы", "тем")}</span>
            </span>
          </div>`
        : (() => {
            const modDoneTopics = isStudentPreview
              ? visibleTopics.filter((t) => t.steps.length > 0 && t.steps.every((ref) => isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx))).length
              : 0;
            return `<button type="button" class="crs-mod-head" data-a="ta-mod-toggle" data-mod="${esc(mod.id)}" aria-expanded="${isCollapsed ? "false" : "true"}">
            <span class="crs-mod-left">
              <span class="crs-mod-title">Модуль ${esc(String(mod.number))}${mod.title ? ` · ${esc(mod.title)}` : ""}</span>
              ${mod.subtitle ? `<span class="small muted">${esc(mod.subtitle)}</span>` : ""}
            </span>
            <span class="crs-mod-right">
              ${isModHidden ? `<span class="cb-hidden-pill">${uiIcon("eyeOff")}<span>Скрыт</span></span>` : ""}
              <span class="crs-prog-txt tabular-nums">${isStudentPreview ? `${modDoneTopics}/${mod.topics.length}` : `${mod.topics.length} ${ruPlur(mod.topics.length, "тема", "темы", "тем")}`}</span>
              ${uiIcon("chevDown")}
            </span>
          </button>`;
          })();

      const isModPptxBusy = state.pptxExportBusyKey === `module:${mod.id}`;
      const modVisLabel = mod.hidden ? "Показать модуль участникам" : "Скрыть модуль от участников";
      const modActsHTML = !isStudentPreview
        ? `<div class="cb-mod-acts">
            ${isEditingMod
              ? `<button type="button" class="btn primary sm cb-topic-act-btn cb-inline-save-btn" data-a="ta-mod-edit-save" data-mod="${esc(mod.id)}" title="Сохранить" aria-label="Сохранить">${GHOST_CHECK_SVG}</button>
                 <button type="button" class="btn ghost sm cb-topic-act-btn" data-a="ta-mod-edit-open" data-mod="" title="Отмена" aria-label="Отмена">${GHOST_CLOSE_SVG}</button>`
              : `<button type="button" class="btn ghost sm cb-topic-act-btn cb-vis-btn${mod.hidden ? " is-hidden" : ""}" data-a="ta-mod-toggle-hide" data-mod="${esc(mod.id)}" aria-pressed="${mod.hidden ? "true" : "false"}" data-cb-tip="${modVisLabel}" title="${modVisLabel}" aria-label="${modVisLabel}">${uiIcon(mod.hidden ? "eyeOff" : "eye")}</button>
                 <button type="button" class="btn ghost sm cb-topic-act-btn cb-pptx-btn${isModPptxBusy ? " is-busy" : ""}" data-a="ta-mod-export-pptx" data-mod="${esc(mod.id)}" data-cb-tip="Скачать презентацию модуля (.pptx)" title="Презентация модуля (.pptx)" aria-label="Скачать презентацию модуля"${isModPptxBusy ? " disabled" : ""}>${uiIcon("slides")}</button>
                 <button type="button" class="btn ghost sm cb-topic-act-btn" data-a="ta-mod-edit-open" data-mod="${esc(mod.id)}" title="Настроить модуль" aria-label="Настроить модуль">${uiIcon("pencil")}</button>
                 <button type="button" class="btn ghost sm cb-topic-act-btn cb-mod-del-btn" data-a="ta-mod-delete" data-mod="${esc(mod.id)}" title="Удалить модуль" aria-label="Удалить модуль">${GHOST_CLOSE_SVG}</button>`}
          </div>`
        : "";

      return `<div class="crs-mod${isModJustCreated ? " is-just-created" : ""}${isModHidden ? " is-hidden-student" : ""}" data-mod-id="${esc(mod.id)}">
        <div class="cb-mod-head-row">
          ${modHeadMainHTML}
          ${modActsHTML}
        </div>
        ${rowsHtml}
      </div>`;
    }).filter(Boolean).join("");

    const ghostModHTML = `<div class="crs-mod cb-ghost-mod-wrap">
      <div class="cb-mod-head-row">
        <button type="button" class="crs-mod-head cb-ghost-mod" data-a="ta-mod-add" title="Добавить модуль ${esc(String(nextModNum))}" aria-label="Добавить модуль ${esc(String(nextModNum))}">
          <span class="crs-mod-left">
            <span class="crs-mod-title cb-ghost-title">Модуль ${esc(String(nextModNum))} · Новый модуль ${esc(String(nextModNum))}</span>
            <span class="small cb-ghost-sub">${nextModNum === 1 ? "Нажмите +, чтобы создать первый модуль курса" : "Нажмите +, чтобы добавить модуль в программу"}</span>
          </span>
          <span class="crs-mod-right">
            <span class="cb-ghost-plus-btn is-mod" aria-hidden="true">${GHOST_PLUS_SVG}</span>
          </span>
        </button>
        <span class="cb-mod-acts cb-ghost-acts-spacer" aria-hidden="true"></span>
      </div>
    </div>`;

    if (!blocks) {
      if (!isStudentPreview) return ghostModHTML;
      const hasHiddenSteps = (courseObj && Array.isArray(courseObj.templateSteps) && courseObj.templateSteps.length > 0);
      return `<div class="cb-empty-program">
        <b>${hasHiddenSteps ? "Все модули и темы скрыты от участников" : "В курсе пока нет модулей и тем"}</b>
        <span class="small muted">${hasHiddenSteps ? "Откройте нужные модули или темы в редакторе, чтобы участники увидели программу." : "Модули и темы появятся здесь после публикации автором."}</span>
      </div>`;
    }
    return `${blocks}${!isStudentPreview ? ghostModHTML : ""}`;
  }

  function renderModulesSyllabusHTML(courseObj, hier, isCreate, isStudentPreview) {
    return `<div class="cb-syllabus-card card pad-lg">
      <div class="crs-syllabus-body" id="cb-syllabus-body">
        ${renderSyllabusModulesListHTML(courseObj, hier, isStudentPreview)}
      </div>
    </div>`;
  }

  function renderTopicStudioHTML(courseObj, hier, mode) {
    const topic = findTopicInHierarchy(hier, state.courseTopicId) || hier.topics[0] || null;
    if (!topic) return "";
    const topicPos = Math.max(0, hier.topics.findIndex((t) => t.id === topic.id));
    const stepsList = topic.steps || [];
    const stepIdx = stepsList.length ? Math.max(0, Math.min(stepsList.length - 1, Number(state.courseStepIdx) || 0)) : 0;
    const activeRef = stepsList[stepIdx] || null;
    const canEdit = isCourseEditable(courseObj);
    const isPreviewView = Boolean(!canEdit || state.coursePreviewMode || state.courseTopicMode === "preview");

    if (!isPreviewView && activeRef && state.editingStepIdx !== activeRef.flatIdx) {
      loadStepIntoEditor(activeRef.step, activeRef.flatIdx, { openLegacyForm: false });
      state.topicTitleDraft = topic.title || "";
      state.topicCodeDraft = topic.code || "";
    }

    const drawerHtml = state.courseTopicDrawerOpen
      ? `<div class="card crs-drawer" id="cb-topic-drawer" aria-label="Темы курса">
          <div class="crs-drawer-head small muted"><b>Темы курса «${esc(courseObj.title)}»</b></div>
          <div class="crs-drawer-list">
            ${hier.topics.map((t) => {
              const isCur = t.id === topic.id;
              const tDone = isPreviewView
                ? (t.steps || []).filter((ref) => isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx)).length
                : 0;
              const tCompleted = isPreviewView && t.steps.length > 0 && tDone >= t.steps.length;
              return `<button type="button" class="crs-drawer-item${isCur ? " is-cur" : ""}${tCompleted ? " is-done" : ""}" data-a="ta-topic-open" data-topic-id="${esc(t.id)}">
                <span class="crs-drawer-info">
                  <span class="crs-drawer-title${t.title ? "" : " is-placeholder"}">${esc(t.title || "Без названия")}</span>
                  <span class="small muted tabular-nums">Модуль ${t.moduleNumber} · ${isPreviewView ? `${tDone}/${t.steps.length}` : t.steps.length} ${ruPlur(t.steps.length, "шаг", "шага", "шагов")}</span>
                </span>
                ${isCur ? `<span class="badge">Открыта</span>` : uiIcon("arrow")}
              </button>`;
            }).join("")}
          </div>
        </div>`
      : "";

    const stripHtml = `${stepsList.map((ref, idx) => {
      const cur = idx === stepIdx;
      const pillStep = (cur && !isPreviewView) ? state.newStep : ref.step;
      const titleStr = `${idx + 1}. ${(pillStep && pillStep.title) || ref.step.title || stepKindRu(pillStep)}`;
      if (isPreviewView) {
        const done = isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx);
        const lk = stepLogicalKind(ref.step);
        const doneHint = done ? (lk === "theory" ? " — просмотрено" : " — выполнено") : "";
        const cls = `crs-step-pill ${stepKindBadgeClass(ref.step)}${cur ? " is-cur" : ""}${done ? " is-done" : ""}`;
        return `<button type="button" class="${cls}" role="tab" data-a="ta-topic-step-pick" data-idx="${idx}" aria-selected="${cur ? "true" : "false"}"${cur ? ' aria-current="step"' : ""} title="${esc(titleStr + doneHint)}">
        ${uiIcon(stepStudentIconName(ref.step))}
        ${done ? `<span class="cb-step-done-badge" aria-hidden="true">${uiIcon("check")}</span>` : ""}
      </button>`;
      }
      const kindOpen = state.stepKindMenuIdx === idx;
      const justAdded = Boolean(state.justAddedStepId && ref.step && ref.step.id === state.justAddedStepId);
      const cls = `cb-step-pill-edit ${stepKindBadgeClass(pillStep)}${cur ? " is-cur" : ""}${justAdded ? " is-just-added" : ""}`;
      return `<div class="${cls}" data-step-drag-idx="${idx}" data-step-idx="${idx}">
        <span class="cb-step-drag-grip" data-step-grip="${idx}" data-tip="Потяните, чтобы переставить" aria-label="Переставить шаг">${uiIcon("grip4")}</span>
        <button type="button" class="cb-step-pill-main" role="tab" data-a="ta-topic-step-pick" data-idx="${idx}" aria-selected="${cur ? "true" : "false"}"${cur ? ' aria-current="step"' : ""} title="${esc(titleStr)}">
          ${uiIcon(stepStudentIconName(pillStep))}
        </button>
        <button type="button" class="cb-step-mini-btn${kindOpen ? " is-on" : ""}" data-a="ta-step-kind-menu" data-idx="${idx}" aria-label="Изменить тип шага" aria-expanded="${kindOpen ? "true" : "false"}" title="Тип шага">${uiIcon("pencil")}</button>
        <button type="button" class="cb-step-mini-btn is-del" data-a="ta-topic-step-delete" data-idx="${idx}" aria-label="Удалить шаг" title="Удалить шаг">${uiIcon("close")}</button>
      </div>`;
    }).join("")}
    ${!isPreviewView && state.stepAddMenuOpen ? `<span class="cb-step-pill-draft-slot" aria-hidden="true">${uiIcon("plus")}<span>Новый шаг</span></span>` : ""}
    ${!isPreviewView ? `<button type="button" class="crs-step-pill cb-step-pill-add${state.stepAddMenuOpen ? " is-open" : ""}" data-a="ta-topic-step-add-toggle" title="${state.stepAddMenuOpen ? "Закрыть выбор типа шага" : "Добавить новый шаг в тему"}"><span class="cb-add-plus" aria-hidden="true">+</span><span>${state.stepAddMenuOpen ? "Отмена" : "Шаг"}</span></button>` : ""}`;

    const kindMenuTarget = (!isPreviewView && state.stepKindMenuIdx >= 0 && stepsList[state.stepKindMenuIdx])
      ? stepsList[state.stepKindMenuIdx]
      : null;
    const activeKind = stepLogicalKind(state.newStep);
    const activeQtype = state.newStep.qtype || "single";
    const kindBarHtml = kindMenuTarget
      ? `<div class="cb-step-kind-bar" role="group" aria-label="Тип шага ${state.stepKindMenuIdx + 1}">
          ${STEP_TYPE_OPTIONS.map((opt) => {
            const isOn = opt.kind === "test"
              ? (isQuizKind(activeKind) && (opt.qtype === "single" ? (activeQtype === "single" || activeQtype === "multi") : activeQtype === opt.qtype))
              : activeKind === opt.kind;
            return `<button type="button" class="cb-pick-chip${isOn ? " is-on" : ""}" data-a="ta-step-kind-pick" data-kind="${opt.kind}"${opt.qtype ? ` data-qtype="${opt.qtype}"` : ""}>${uiIcon(opt.icon)}<span>${esc(opt.label)}</span></button>`;
          }).join("")}
        </div>`
      : "";

    const addBarHtml = (!isPreviewView && state.stepAddMenuOpen)
      ? `<div class="cb-step-add-bar is-entering">
          ${STEP_TYPE_OPTIONS.map((opt) => `<button type="button" class="cb-pick-chip" data-a="ta-topic-step-create" data-kind="${opt.kind}"${opt.qtype ? ` data-qtype="${opt.qtype}"` : ""}>${uiIcon(opt.icon)}<span>${esc(opt.label)}</span></button>`).join("")}
        </div>`
      : "";

    const nav = resolveTopicNavContext(hier, topic, stepIdx);
    let mainBody = "";
    if (!activeRef) {
      mainBody = `<div class="cb-empty-program">
        <b>В теме пока нет шагов</b>
        <span class="small muted">Добавьте теоретический блок с памяткой «Запомните сразу» или тестовый вопрос.</span>
        <div class="row" style="gap:6px;flex-wrap:wrap">
          <button type="button" class="btn primary sm" data-a="ta-topic-step-create" data-kind="theory">+ Теория</button>
          <button type="button" class="btn soft sm" data-a="ta-topic-step-create" data-kind="test" data-qtype="single">+ Выбор ответа</button>
        </div>
      </div>`;
    } else if (isPreviewView) {
      const useDraftStep = !state.coursePreviewMode && state.editingStepIdx === activeRef.flatIdx;
      const previewStep = useDraftStep ? buildStepPayloadFromEditor() : activeRef.step;
      const previewKey = useDraftStep ? "__live__" : stepPreviewKey(activeRef.step, activeRef.flatIdx);
      mainBody = renderStudentStepCardHTML(previewStep, previewKey, {
        hasNext: nav.hasNext,
        hasNextStep: nav.hasNextStep,
        nextCardLabel: nav.nextCardLabel,
        isDone: isPreviewStepDone(courseObj.id, activeRef.step, activeRef.flatIdx),
        nextAction: "ta-topic-step-next"
      });
    } else {
      const ns = state.newStep;
      const cardJustAdded = Boolean(state.justAddedStepId && activeRef && activeRef.step && activeRef.step.id === state.justAddedStepId);
      const saveSt = state.stepSaveStatus || "idle";
      const saveCls = saveSt === "saving" ? "is-saving" : (saveSt === "error" ? "is-err" : "is-saved");
      const saveLbl = saveSt === "saving"
        ? "Сохраняю…"
        : (saveSt === "error" ? "Не удалось сохранить" : (saveSt === "saved" ? "Сохранено ✓" : "Сохраняется автоматически ✓"));
      mainBody = `<form class="card pad-lg cb-step-editor-card${cardJustAdded ? " is-just-added" : ""}" id="cb-lesson-form" data-f="ta-step-form" data-id="${esc(courseObj.id)}">
          ${renderStepEditorToolbarHTML(ns)}
          <fieldset class="cb-notch-field">
            <legend><label for="cb-ns-title">Заголовок шага</label></legend>
            <input class="cb-notch-input" id="cb-ns-title" data-ta-input="nsTitle" value="${esc(ns.title)}" placeholder="Например: Основные правила или Контрольный тест">
          </fieldset>
          ${renderStepEditorFieldsHTML(ns)}
          <div class="cb-step-form-foot">
            <span class="cb-save-status ${saveCls}" id="cb-step-save-status" aria-live="polite">
              <span class="cb-save-dot" aria-hidden="true"></span>
              <span class="cb-save-txt">${saveLbl}</span>
            </span>
            <button type="submit" class="btn primary sm">Сохранить шаг</button>
          </div>
        </form>`;
    }

    const topicTitleVal = (typeof state.topicTitleDraft === "string") ? state.topicTitleDraft : (topic.title || "");
    const headTitleHtml = isPreviewView
      ? `<h2 class="h2">${esc(topic.title || "Без названия")}</h2>`
      : `<div class="cb-topic-title-bar">
          <input class="ta-input cb-topic-title-inp" data-ta-input="topicTitle" value="${esc(topicTitleVal)}" placeholder="Название темы" aria-label="Название темы">
          <button type="button" class="btn soft sm" data-a="ta-topic-meta-save">Сохранить тему</button>
          <button type="button" class="btn ghost sm cb-step-del-btn" data-a="ta-topic-delete" data-topic-id="${esc(topic.id)}" title="Удалить тему">${uiIcon("trash")}</button>
        </div>`;

    return `<section class="crs-root crs-player cb-topic-studio" id="ta-course-builder"${mode === "create" ? ' data-creator-topic="1"' : ""} aria-label="${esc(topic.title || "Новая тема")}">
      ${mode === "create" ? `<div id="cb-creator" class="cb-ws-top">
        <span class="small muted"><b>Черновик нового курса</b> · ${esc(courseObj.title)}</span>
        <button type="button" class="btn primary sm" data-a="ta-nc-submit">Создать курс</button>
      </div>` : ""}
      ${(state.coursePreviewMode && canEdit) ? `<div class="cb-ws-top">
        <button type="button" class="btn ghost sm" data-a="ta-course-student-preview">← Вернуться в редактор</button>
        <span class="cb-count-pill">Режим ученика</span>
      </div>` : ""}
      ${mode !== "create" ? renderSdoCrumbsHTML(resolveCourseCategoryPath(courseObj), { navAct: "ta-sdo-crumb-go", courseTitle: courseObj.title, topicTitle: topic.title || "Без названия" }) : ""}
      <div class="crs-head">
        <div class="crs-head-actions">
          <button type="button" class="btn sm" data-a="ta-topic-close">${uiIcon("back")}<span>К модулям и темам</span></button>
        </div>
        ${(canEdit && !state.coursePreviewMode) ? `<div class="crs-head-actions">
          <div class="hh-seg compact" role="group" aria-label="Режим темы">
            <button type="button" data-a="ta-topic-mode" data-mode="edit" aria-pressed="${!isPreviewView ? "true" : "false"}">Редактор</button>
            <button type="button" data-a="ta-topic-mode" data-mode="preview" aria-pressed="${isPreviewView ? "true" : "false"}">Глазами ученика</button>
          </div>
          ${(() => {
            const isTopicHeadBusy = state.pptxExportBusyKey === `topic:${topic.id}`;
            const isTopicPdfBusy = state.pdfExportBusyKey === `topic:${topic.id}`;
            const visTitle = topic.hidden ? "Показать тему участникам" : "Скрыть тему от участников";
            return `<button type="button" class="btn sm cb-pptx-head-btn cb-vis-head-btn${topic.hidden ? " is-hidden" : ""}" data-a="ta-topic-toggle-hide" data-topic-id="${esc(topic.id)}" aria-pressed="${topic.hidden ? "true" : "false"}" data-cb-tip="${visTitle}" title="${visTitle}" aria-label="${visTitle}">${uiIcon(topic.hidden ? "eyeOff" : "eye")}<span>${topic.hidden ? "Скрыта" : "Скрыть"}</span></button><button type="button" class="btn sm cb-pptx-head-btn${isTopicHeadBusy ? " is-busy" : ""}" data-a="ta-topic-export-pptx" data-topic-id="${esc(topic.id)}" data-cb-tip="Скачать презентацию по теме (.pptx)" title="Презентация по теме (.pptx)" aria-label="Скачать презентацию по теме"${isTopicHeadBusy ? " disabled" : ""}>${uiIcon("slides")}<span>${isTopicHeadBusy ? "…" : "PPTX"}</span></button><button type="button" class="btn sm cb-pptx-head-btn cb-pdf-head-btn${isTopicPdfBusy ? " is-busy" : ""}" data-a="ta-topic-export-pdf" data-topic-id="${esc(topic.id)}" data-cb-tip="Скачать PDF-конспект темы (Typst)" title="PDF-конспект темы (.pdf)" aria-label="Скачать PDF-конспект темы"${isTopicPdfBusy ? " disabled" : ""}>${uiIcon("doc")}<span>${isTopicPdfBusy ? "…" : "PDF"}</span></button>`;
          })()}
        </div>` : ""}
        <div class="crs-head-title">
          <div class="small muted">${esc(courseObj.title)} · Модуль ${esc(String(topic.moduleNumber))}${!isPreviewView && topic.moduleHidden ? " · Модуль скрыт от участников" : ""}</div>
          ${headTitleHtml}
        </div>
      </div>

      ${drawerHtml}

      <div class="crs-step-strip" role="tablist" aria-label="Шаги темы">${stripHtml}</div>
      ${kindBarHtml}${addBarHtml}

      ${mainBody}

      <div class="crs-nav-foot">
        <button type="button" class="btn" data-a="ta-topic-step-prev"${nav.hasPrev ? "" : " disabled"}${nav.prevTitle ? ` title="${esc(nav.prevTitle)}"` : ""}>${uiIcon("back")}<span>${esc(nav.prevFootLabel)}</span></button>
        <button type="button" class="btn" data-a="ta-topic-step-next"${nav.hasNext ? "" : " disabled"}${nav.nextTitle ? ` title="${esc(nav.nextTitle)}"` : ""}><span>${esc(nav.nextFootLabel)}</span>${uiIcon("arrow")}</button>
      </div>
    </section>`;
  }

  function renderUnifiedCourseStudioHTML(courseObj, mode) {
    if (!courseObj) return "";
    const canEdit = isCourseEditable(courseObj);
    const isCreate = canEdit && mode === "create";
    const steps = courseObj.templateSteps || [];
    const hier = normalizeCourseHierarchy(steps);
    const showStudentView = Boolean(!canEdit || state.coursePreviewMode);
    const viewHier = showStudentView ? filterVisibleHierarchy(hier) : hier;

    if (state.courseTopicId && (!showStudentView || findTopicInHierarchy(viewHier, state.courseTopicId))) {
      return renderTopicStudioHTML(courseObj, viewHier, mode);
    }

    const toneCls = courseToneClass(courseObj.tone || courseObj.subject, courseObj.title);
    const groups = courseDisplayGroups(courseObj);
    const isPub = courseObj.isPublished !== false;

    if (showStudentView) {
      const visibleStepsCount = viewHier.topics.reduce((acc, t) => acc + (t.steps || []).length, 0);
      const doneSteps = viewHier.topics.reduce((acc, t) => acc + (t.steps || []).filter((ref) => isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx)).length, 0);
      const doneTopics = viewHier.topics.filter((t) => t.steps.length > 0 && t.steps.every((ref) => isPreviewStepDone(courseObj.id, ref.step, ref.flatIdx))).length;
      const pct = visibleStepsCount ? Math.round((doneSteps / visibleStepsCount) * 100) : 0;
      const topLeftBtn = canEdit
        ? `<button type="button" class="btn ghost sm" data-a="ta-course-student-preview">← Вернуться в редактор</button>`
        : `<button type="button" class="btn ghost sm" data-a="ta-course-back">← Все курсы</button>`;
      const topRightBadge = canEdit
        ? `<span class="cb-count-pill">Программа курса глазами ученика</span>`
        : "";
      const bodySyllabusHTML = visibleStepsCount > 0
        ? renderSyllabusModulesListHTML(courseObj, viewHier, true)
        : `<div class="cb-sdo-empty"><div class="stack" style="gap:4px"><b>Модули и уроки этого курса скоро появятся</b><span class="small muted">Курс в разработке: следите за обновлениями в каталоге.</span></div></div>`;
      return `<section class="cb-shell" id="ta-course-builder" aria-label="${canEdit ? "Просмотр курса глазами ученика" : esc(courseObj.title)}">
        ${isCreate ? '<div id="cb-creator" hidden></div>' : ""}
        <div class="cb-ws-top">
          ${topLeftBtn}
          <div class="cb-ws-top-right">
            ${doneSteps > 0 ? `<button type="button" class="btn ghost sm" data-a="ta-preview-progress-reset">${uiIcon("repeat")}<span>Сбросить прогресс</span></button>` : ""}
            ${topRightBadge}
          </div>
        </div>
        <div class="card pad-lg crs-course-hero">
          <div class="crs-course-head">
            <div class="crs-course-title-wrap">
              <div>
                <h2 class="h2">${esc(courseObj.title)}</h2>
                <p class="small muted">${esc(courseObj.description || courseObj.subject || "Программа курса по модулям и темам")}</p>
              </div>
            </div>
            <div class="crs-course-prog">
              <span class="crs-prog-txt tabular-nums">${doneSteps}/${visibleStepsCount} шагов · ${doneTopics}/${viewHier.topics.length} тем · ${pct}%</span>
              <div class="crs-prog-bar"><span class="crs-prog-fill" style="width:${pct}%"></span></div>
            </div>
          </div>
          <div class="crs-syllabus-body">
            ${bodySyllabusHTML}
          </div>
        </div>
      </section>`;
    }

    if (isCreate) {
      const nc = state.newCourse;
      const detailTab = state.courseDetailTab === "settings" ? "settings" : "program";
      return `<section class="cb-shell" id="ta-course-builder" aria-label="Создание курса">
        <div id="cb-creator" class="stack" style="gap:16px">
          <div class="cb-ws-top">
            <button type="button" class="btn ghost sm" data-a="ta-course-form-toggle">← Все курсы</button>
            <div class="cb-ws-top-right">
              <button type="button" class="btn soft sm" data-a="ta-course-student-preview">${uiIcon("eye")}<span>Глазами ученика</span></button>
              <button type="button" class="cb-status-btn${isPub ? " is-pub" : ""}" data-a="ta-nc-publish-toggle"><span class="cb-status-dot${isPub ? " is-pub" : ""}">${isPub ? "Опубликован" : "Черновик"}</span></button>
              <button type="button" class="btn primary sm" data-a="ta-nc-submit">Создать курс</button>
            </div>
          </div>

          <div class="cb-hero ${toneCls}">
            <div class="cb-hero-body">
              <div class="cb-hero-top">
                <div class="cb-hero-heading">
                  <h2 class="cb-hero-title">${esc(courseObj.title)}</h2>
                  <div class="cb-hero-badges">
                    <span class="small muted">${esc(String(courseObj.subject || "").trim() || "Новый курс")}</span>
                  </div>
                </div>
                <div class="cb-group-pills">
                  ${groups.length ? groups.map((g) => `<span class="cb-mini-chip">${esc(g)}</span>`).join("") : `<span class="cb-mini-chip">По коду приглашения</span>`}
                </div>
              </div>
              <p class="cb-hero-desc">${esc(courseObj.description || "Задайте название и направление, настройте модули и темы ниже.")}</p>
            </div>
            <div class="cb-ws-meta-strip">
              <span class="small muted ta-num">${hier.modules.length} ${ruPlur(hier.modules.length, "модуль", "модуля", "модулей")} · ${hier.topics.length} ${ruPlur(hier.topics.length, "тема", "темы", "тем")} · ${steps.length} ${ruPlur(steps.length, "шаг", "шага", "шагов")}</span>
              <span class="small muted">Создание и редактирование в едином формате</span>
            </div>
          </div>

          <div class="cb-tabs" role="tablist" aria-label="Разделы нового курса">
            <button type="button" class="cb-tab-btn${detailTab === "program" ? " is-active" : ""}" role="tab" aria-selected="${detailTab === "program" ? "true" : "false"}" data-a="ta-nc-step" data-step="1">Модули и темы (${hier.topics.length})</button>
            <button type="button" class="cb-tab-btn${detailTab === "settings" ? " is-active" : ""}" role="tab" aria-selected="${detailTab === "settings" ? "true" : "false"}" data-a="ta-nc-step" data-step="2">О курсе и доступ</button>
          </div>

          ${detailTab === "settings"
            ? `<form class="cb-panel" data-f="ta-course-form">
                <b>Параметры курса и доступ</b>
                ${renderCourseIdentityFieldsHTML(nc, "create")}
                <div class="cb-creator-foot">
                  <button type="button" class="btn ghost" data-a="ta-nc-step" data-step="1">← К модулям и темам</button>
                  <button type="submit" class="btn primary">Создать курс</button>
                </div>
              </form>`
            : `<div class="cb-panel cb-create-passport">
                <div class="ta-two-cols">
                  <fieldset class="stu-notch-field">
                    <legend><label for="cb-nc-title-quick">Название курса</label></legend>
                    <input class="stu-notch-input" id="cb-nc-title-quick" data-ta-input="ncTitle" value="${esc(nc.title)}" placeholder="Например: Основы Python, Английский B1 или Базы данных">
                  </fieldset>
                  <div class="cb-field">
                    <span class="cb-label">Стартовый шаблон</span>
                    <div class="cb-chip-row">
                      ${COURSE_PRESETS.map((p) => `<button type="button" class="cb-pick-chip${nc.preset === p.id ? " is-on" : ""}" data-a="ta-nc-preset" data-preset="${esc(p.id)}">${esc(p.title)}</button>`).join("")}
                    </div>
                  </div>
                </div>
                <fieldset class="stu-notch-field">
                  <legend><label for="cb-nc-subject-quick">Направление</label></legend>
                  <input class="stu-notch-input" id="cb-nc-subject-quick" data-ta-input="ncSubject" value="${esc(nc.subject || "")}" placeholder="Укажите направление курса">
                </fieldset>
              </div>
              ${renderModulesSyllabusHTML(courseObj, hier, true, false)}`}
        </div>
      </section>`;
    }

    const mats = (state.data.materials || []).filter((m) => m.courseId === courseObj.id);
    const detailTab = (state.courseDetailTab === "materials" || state.courseDetailTab === "settings") ? state.courseDetailTab : "program";

    return `<section class="cb-shell" id="ta-course-builder" aria-label="Редактор курса">
      <div class="cb-ws-top">
        <button type="button" class="btn ghost sm" data-a="ta-course-back">← Все курсы</button>
        <div class="cb-ws-top-right">
          <button type="button" class="btn soft sm" data-a="ta-course-student-preview">${uiIcon("eye")}<span>Глазами ученика</span></button>
          <button type="button" class="cb-status-btn${isPub ? " is-pub" : ""}" data-a="ta-course-quick-publish" data-id="${esc(courseObj.id)}"><span class="cb-status-dot${isPub ? " is-pub" : ""}">${isPub ? "Опубликован" : "Черновик"}</span></button>
        </div>
      </div>
      ${renderSdoCrumbsHTML(resolveCourseCategoryPath(courseObj), { navAct: "ta-sdo-crumb-go", courseTitle: courseObj.title })}

      <div class="cb-hero ${toneCls}">
        <div class="cb-hero-body">
          <div class="cb-hero-top">
            <div class="cb-hero-heading">
              <h2 class="cb-hero-title">${esc(courseObj.title)}</h2>
              ${String(courseObj.subject || "").trim() ? `<div class="cb-hero-badges"><span class="small muted">${esc(String(courseObj.subject).trim())}</span></div>` : ""}
            </div>
            <div class="cb-group-pills">
              ${groups.length ? groups.map((g) => `<span class="cb-mini-chip">${esc(g)}</span>`).join("") : `<span class="cb-mini-chip">Доступ по коду</span>`}
            </div>
          </div>
          ${courseObj.description ? `<p class="cb-hero-desc">${esc(courseObj.description)}</p>` : ""}
        </div>
        <div class="cb-ws-meta-strip">
          <span class="small muted ta-num">${hier.modules.length} ${ruPlur(hier.modules.length, "модуль", "модуля", "модулей")} · ${hier.topics.length} ${ruPlur(hier.topics.length, "тема", "темы", "тем")} · ${steps.length} ${ruPlur(steps.length, "шаг", "шага", "шагов")} · ${mats.length} ${ruPlur(mats.length, "материал", "материала", "материалов")}</span>
          ${(courseObj.inviteCode || courseObj.code) ? `<div class="cb-ws-invite">
            <div class="cb-ws-invite-code">
              <span class="small muted">Код курса:</span>
              <b class="ta-invite-code">${esc(courseObj.inviteCode || courseObj.code)}</b>
            </div>
            <div class="cb-ws-invite-acts">
              <button type="button" class="btn ghost sm" data-a="ta-copy-invite" data-code="${esc(courseObj.inviteCode || courseObj.code)}">Скопировать</button>
              <button type="button" class="btn ghost sm" data-a="ta-regen-invite" data-id="${esc(courseObj.id)}" title="Сгенерировать новый уникальный код">Обновить код</button>
            </div>
          </div>` : ""}
        </div>
      </div>

      <div class="cb-tabs" role="tablist" aria-label="Разделы курса">
        <button type="button" class="cb-tab-btn${detailTab === "program" ? " is-active" : ""}" role="tab" aria-selected="${detailTab === "program" ? "true" : "false"}" data-a="ta-course-detail-tab" data-tab="program">Модули и темы (${hier.topics.length})</button>
        <button type="button" class="cb-tab-btn${detailTab === "materials" ? " is-active" : ""}" role="tab" aria-selected="${detailTab === "materials" ? "true" : "false"}" data-a="ta-course-detail-tab" data-tab="materials">Материалы (${mats.length})</button>
        <button type="button" class="cb-tab-btn${detailTab === "settings" ? " is-active" : ""}" role="tab" aria-selected="${detailTab === "settings" ? "true" : "false"}" data-a="ta-course-detail-tab" data-tab="settings">Настройки</button>
      </div>

      ${detailTab === "materials"
        ? renderCourseMaterialsTabHTML(courseObj, mats)
        : (detailTab === "settings"
          ? renderCourseSettingsTabHTML(courseObj)
          : renderModulesSyllabusHTML(courseObj, hier, false, false))}
    </section>`;
  }

  function renderCourseMaterialsTabHTML(cur, mats) {
    return `<div class="cb-panel cb-mat-panel">
        <div class="ta-row-between">
          <div class="cb-mat-head-title">
            <b>Материалы (${mats.length})</b>
            <span class="small muted">Файлы до 5 ГБ, шпаргалки и ссылки</span>
          </div>
          <button type="button" class="btn ${state.matFormOpen ? "ghost" : "soft"} sm" data-a="ta-mat-form-toggle">${state.matFormOpen ? "Скрыть" : "+ Материал"}</button>
        </div>
        ${state.matFormOpen ? renderMatFormBoxHTML(cur) : ""}
        ${mats.length
          ? `<div class="cb-mat-list">${mats.map((m) => `<div class="cb-mat-row">
              <div class="cb-mat-row-head">
                <span class="cb-mat-row-title">${esc(m.title)}</span>
              </div>
              ${m.contentMd ? `<div class="cb-mat-row-body">${renderMarkdownBodyHTML(m.contentMd)}</div>` : ""}
            </div>`).join("")}</div>`
          : `<div class="small muted">Материалов пока нет — прикрепите файл до 5 ГБ или добавьте памятку.</div>`}
      </div>`;
  }

  function renderCourseSettingsTabHTML(cur) {
    if (!Array.isArray(state.editCourse.groups) || state.editCourse._courseId !== cur.id) {
      state.editCourse = {
        _courseId: cur.id,
        code: cur.code || "",
        title: cur.title || "",
        subject: cur.subject || "",
        categoryPath: resolveCourseCategoryPath(cur),
        tone: courseToneId(cur),
        groups: courseDisplayGroups(cur),
        groupDraft: "",
        description: cur.description || "",
        isPublished: cur.isPublished !== false
      };
    }
    const ec = state.editCourse;
    const isDeleteAsk = state.deleteConfirmCourseId === cur.id;

    return `<form class="cb-panel" data-f="ta-course-edit-form" data-id="${esc(cur.id)}">
        <b>Основные настройки курса</b>
        ${renderCourseIdentityFieldsHTML(ec, "edit")}
        <div class="row" style="justify-content:flex-end">
          <button type="submit" class="btn primary">Сохранить настройки</button>
        </div>
      </form>
      <div class="cb-danger-zone">
        <div>
          <b>Удалить курс «${esc(cur.title)}»</b>
          <div class="small muted">Курс, программа и прикреплённые материалы будут удалены.</div>
        </div>
        ${isDeleteAsk
          ? `<div class="row" style="gap:8px">
              <button type="button" class="btn danger sm" data-a="ta-course-delete-confirm" data-id="${esc(cur.id)}">Подтвердить удаление</button>
              <button type="button" class="btn ghost sm" data-a="ta-course-delete-ask" data-id="">Отмена</button>
            </div>`
          : `<button type="button" class="btn ghost sm" data-a="ta-course-delete-ask" data-id="${esc(cur.id)}">Удалить курс</button>`}
      </div>`;
  }

  function renderCourseWorkspaceHTML(cur) {
    return renderUnifiedCourseStudioHTML(cur, "edit");
  }

  function viewCourseBuilder() {
    syncUserSession();
    TA.ensureStepDragListeners();
    setStandalone(false);
    ensureLoaded(false);
    if (state.courseFormOpen && !isStudentSiteRole()) {
      return renderNewCourseBoxHTML();
    }
    const courses = getAllCatalogCourses();
    const cur = state.courseOpenId ? courses.find((c) => c.id === state.courseOpenId) : null;
    if (cur) return renderCourseWorkspaceHTML(cur);
    return renderCourseCatalogHTML(courses);
  }

  function handleCourseBuilderInput(key, val, id, ds) {
    if (key === "courseSearch") {
      state.courseSearch = val;
      const rawAll = getAllCatalogCourses();
      const courses = isStudentSiteRole() ? rawAll.filter((c) => c && c.isPublished !== false) : rawAll;
      const sdoCtx = buildSdoRuntimeTree(courses);
      const dirs = buildCourseDirections();
      const doc = typeof document !== "undefined" ? document : null;
      const gridEl = doc ? doc.getElementById("cb-course-grid") : null;
      if (gridEl) gridEl.innerHTML = renderCourseGridHTML(courses, sdoCtx);
      const otherId = id === "cb-course-search-modal" ? "cb-course-search" : "cb-course-search-modal";
      const otherEl = doc ? doc.getElementById(otherId) : null;
      if (otherEl && otherEl.value !== val) otherEl.value = val;
      const subBtn = doc ? doc.getElementById("cb-filter-submit-btn") : null;
      if (subBtn) {
        const cnt = filterCatalogCourses(courses, sdoCtx, dirs).length;
        subBtn.textContent = `Показать ${cnt} ${ruPlur(cnt, "курс", "курса", "курсов")}`;
      }
      return true;
    }
    if (key === "courseDirSearch") {
      state.courseDirQ = val;
      const doc = typeof document !== "undefined" ? document : null;
      const listEl = doc ? doc.getElementById("cb-flt-dir-list") : null;
      if (listEl) listEl.innerHTML = renderCourseDirPickerList(buildCourseDirections(), state.courseDirection || "all", val);
      const clrBtn = doc ? doc.getElementById("cb-flt-dir-q-clear") : null;
      if (clrBtn) {
        const hasVal = !!String(val || "").trim();
        clrBtn.hidden = !hasVal;
        if (typeof clrBtn.setAttribute === "function") clrBtn.setAttribute("aria-hidden", hasVal ? "false" : "true");
      }
      return true;
    }
    if (key === "courseTopicSearch") {
      state.courseTopicSearch = val;
      const sbEl = typeof document !== "undefined" ? document.getElementById("cb-syllabus-body") : null;
      const curObj = getActiveStudioCourse();
      if (sbEl && curObj) {
        const rawHier = normalizeCourseHierarchy(curObj.templateSteps || []);
        const dispHier = state.coursePreviewMode ? filterVisibleHierarchy(rawHier) : rawHier;
        sbEl.innerHTML = renderSyllabusModulesListHTML(curObj, dispHier, !!state.coursePreviewMode);
      }
      return true;
    }
    if (key === "modTitle") { state.modEditDraft.title = val; return true; }
    if (key === "modSubtitle") { state.modEditDraft.subtitle = val; return true; }
    if (key === "inlineTopicCode") {
      if (!state.topicEditDraft) state.topicEditDraft = { code: "", title: "" };
      state.topicEditDraft.code = val;
      return true;
    }
    if (key === "inlineTopicTitle") {
      if (!state.topicEditDraft) state.topicEditDraft = { code: "", title: "" };
      state.topicEditDraft.title = val;
      return true;
    }
    if (key === "topicTitle") { state.topicTitleDraft = val; return true; }
    if (key === "topicCode") { state.topicCodeDraft = val; return true; }
    if (key === "ncTitle" || key === "ncSubject" || key === "ncDesc") {
      if (key === "ncTitle") state.newCourse.title = val;
      else if (key === "ncSubject") state.newCourse.subject = val;
      else state.newCourse.description = val;
      if (typeof document !== "undefined" && typeof document.querySelector === "function") {
        if (key === "ncTitle") {
          const hEl = document.querySelector("#cb-creator .cb-hero-title");
          if (hEl) hEl.textContent = String(val || "").trim() || "Новый курс";
        } else if (key === "ncDesc") {
          const dEl = document.querySelector("#cb-creator .cb-hero-desc");
          if (dEl) dEl.textContent = String(val || "").trim() || "Задайте название и направление, настройте модули и темы ниже.";
        }
      }
      return true;
    }
    if (key === "ncCategory") { state.newCourse.categoryPath = String(val || ""); return true; }
    if (key === "ncGroupDraft") { state.newCourse.groupDraft = val; refreshGroupPickerDropdownDOM("nc"); return true; }
    if (key === "ecTitle") { state.editCourse.title = val; return true; }
    if (key === "ecSubject") { state.editCourse.subject = val; return true; }
    if (key === "ecCategory") { state.editCourse.categoryPath = String(val || ""); return true; }
    if (key === "ecGroupDraft") { state.editCourse.groupDraft = val; refreshGroupPickerDropdownDOM("ec"); return true; }
    if (key === "ecDesc") { state.editCourse.description = val; return true; }
    if (key === "ecPublished") { state.editCourse.isPublished = !state.editCourse.isPublished; return true; }
    if (key.startsWith("ns")) {
      if (key === "nsKind") state.newStep.kind = val;
      else if (key === "nsQtype") {
        state.newStep.qtype = val;
        renderApp();
        return true;
      }
      else if (key === "nsTitle") state.newStep.title = val;
      else if (key === "nsModule") state.newStep.module = val;
      else if (key === "nsVideo") state.newStep.videoUrl = val;
      else if (key === "nsDeliverable") {
        state.newStep.deliverableFormat = val;
        syncDeliverableChipsDOM(val);
      }
      else if (key === "nsRubric") state.newStep.rubricText = val;
      else if (key === "nsDeadline") {
        const iso = normalizeDeadlineDateIso(val);
        state.newStep.deadline = iso;
        if (typeof document !== "undefined" && typeof document.getElementById === "function") {
          const clr = document.getElementById("cb-ns-deadline-clear");
          if (clr) {
            if (clr.classList && typeof clr.classList.toggle === "function") clr.classList.toggle("is-hidden", !iso);
            clr.hidden = !iso;
          }
        }
      }
      else if (key === "nsBody") state.newStep.body = val;
      else if (key === "nsBullet") {
        const bi = Number(ds && ds.bulletIdx);
        if (Number.isInteger(bi) && bi >= 0) {
          if (!Array.isArray(state.newStep.bullets)) state.newStep.bullets = [];
          state.newStep.bullets[bi] = val;
        }
      }
      else if (key === "nsCalloutTitle") state.newStep.calloutTitle = val;
      else if (key === "nsCalloutText") state.newStep.calloutText = val;
      else if (key === "nsPrompt") state.newStep.prompt = val;
      else if (key === "nsCode") {
        state.newStep.starterCode = val;
        if (state.codeEditorRun) state.codeEditorRun.stale = true;
      }
      else if (key === "nsSolution") {
        state.newStep.solutionCode = val;
        if (state.codeEditorRun) state.codeEditorRun.stale = true;
      }
      else if (key === "nsOpt") {
        const oi = Number(ds && ds.optIdx);
        if (Number.isInteger(oi) && oi >= 0) {
          if (!Array.isArray(state.newStep.options)) state.newStep.options = [];
          state.newStep.options[oi] = val;
        }
      }
      else if (key === "nsPairL" || key === "nsPairR") {
        const pi = Number(ds && ds.pairIdx);
        if (Number.isInteger(pi) && pi >= 0) {
          if (!Array.isArray(state.newStep.pairs)) state.newStep.pairs = [];
          while (state.newStep.pairs.length <= pi) state.newStep.pairs.push({ l: "", r: "" });
          if (key === "nsPairL") state.newStep.pairs[pi].l = val;
          else state.newStep.pairs[pi].r = val;
        }
      }
      else if (key === "nsOrderItem") {
        const oi = Number(ds && ds.orderIdx);
        if (Number.isInteger(oi) && oi >= 0) {
          if (!Array.isArray(state.newStep.orderItems)) state.newStep.orderItems = [];
          state.newStep.orderItems[oi] = val;
        }
      }
      else if (key === "nsCatName") {
        const ci = Number(ds && ds.catIdx);
        if (ci === 0 || ci === 1) {
          if (!Array.isArray(state.newStep.classifyCats)) state.newStep.classifyCats = ["Верно", "Неверно"];
          state.newStep.classifyCats[ci] = val;
          if (typeof document !== "undefined" && typeof document.querySelectorAll === "function") {
            document.querySelectorAll(`[data-a="ta-step-classify-cat"][data-cat-idx="${ci}"]`).forEach((btn) => {
              btn.textContent = val.trim() || (ci === 0 ? "1" : "2");
            });
          }
        }
      }
      else if (key === "nsClassifyText") {
        const ri = Number(ds && ds.clsIdx);
        if (Number.isInteger(ri) && ri >= 0) {
          if (!Array.isArray(state.newStep.classifyRows)) state.newStep.classifyRows = [];
          while (state.newStep.classifyRows.length <= ri) state.newStep.classifyRows.push({ text: "", answer: 0 });
          state.newStep.classifyRows[ri].text = val;
        }
      }
      else if (key === "nsTestIn" || key === "nsTestOut") {
        const ti = Number(ds && ds.testIdx);
        if (Number.isInteger(ti) && ti >= 0) {
          if (!Array.isArray(state.newStep.tests)) state.newStep.tests = [];
          while (state.newStep.tests.length <= ti) state.newStep.tests.push({ stdin: "", expected: "", hidden: false });
          if (key === "nsTestIn") state.newStep.tests[ti].stdin = val;
          else state.newStep.tests[ti].expected = val;
          if (state.codeEditorRun) state.codeEditorRun.stale = true;
        }
      }
      else if (key === "nsGapsText" || key === "nsGapsDistractors") {
        if (key === "nsGapsText") state.newStep.gapsText = val;
        else state.newStep.gapsDistractors = val;
        if (typeof document !== "undefined" && typeof document.getElementById === "function") {
          const box = document.getElementById("cb-ns-gaps-preview");
          if (box) box.innerHTML = renderGapsPreviewSummaryHTML(state.newStep.gapsText, state.newStep.gapsDistractors);
        }
      }
      else if (key === "nsPunctText") {
        state.newStep.punctText = val;
        const pInfo = parsePunctTemplate(val, state.newStep.punctAnswer);
        state.newStep.punctAnswer = pInfo.answer;
        if (typeof document !== "undefined" && typeof document.getElementById === "function") {
          const digBox = document.getElementById("cb-ns-punct-digits");
          if (digBox) digBox.innerHTML = renderPunctDigitsPickerHTML(state.newStep.punctText, state.newStep.punctAnswer);
          const insBtn = document.getElementById("cb-ns-punct-insert");
          if (insBtn) {
            const nextNum = (pInfo.digits.length ? pInfo.digits[pInfo.digits.length - 1] : 0) + 1;
            insBtn.textContent = `+ Вставить позицию (${nextNum})`;
          }
        }
      }
      else if (key === "nsAnswer") state.newStep.answer = val;
      else if (key === "nsExplain") state.newStep.explain = val;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(false);
      return true;
    }
    if (key === "prevInput") {
      const pk = (ds && ds.pkey) || "";
      if (pk) {
        if (!state.previewAttempts[pk]) state.previewAttempts[pk] = { input: "", checked: false, ok: false };
        state.previewAttempts[pk].input = val;
        if (typeof document !== "undefined" && typeof document.querySelector === "function") {
          const btn = document.querySelector(`[data-a="ta-prev-check"][data-pkey="${pk}"]`);
          if (btn) btn.disabled = !String(val || "").trim();
        }
      }
      return true;
    }
    if (key === "prevCode") {
      const pk = (ds && ds.pkey) || "";
      if (pk) {
        const step = findStepByPreviewKey(pk);
        if (!state.previewAttempts[pk] || typeof state.previewAttempts[pk].code !== "string") {
          state.previewAttempts[pk] = initPreviewAttempt(step || { kind: "code" });
        }
        const att = state.previewAttempts[pk];
        att.code = val;
        att.dirty = true;
        if (typeof document !== "undefined" && typeof document.querySelector === "function") {
          const hasCode = Boolean(String(val || "").trim());
          const runBtn = document.querySelector(`[data-a="ta-prev-code-run"][data-pkey="${pk}"]`);
          if (runBtn) {
            const hasTests = Array.isArray(step && step.tests) && step.tests.some((t) => t && (String(t.stdin || "").trim() || String(t.expected || "").trim()));
            runBtn.disabled = Boolean(att.running || !hasCode || !hasTests);
          }
          const subBtn = document.querySelector(`[data-a="ta-prev-code-submit"][data-pkey="${pk}"]`);
          if (subBtn) subBtn.disabled = !hasCode;
        }
      }
      return true;
    }
    if (key === "nmDocTitle") { state.newMat.docTitle = val; return true; }
    if (key === "nmSection") { state.newMat.section = val; return true; }
    if (key === "nmTitle") { state.newMat.title = val; return true; }
    if (key === "nmFormat") { state.newMat.deliverableFormat = val; return true; }
    if (key === "nmContent") { state.newMat.contentMd = val; return true; }
    return false;
  }

  async function submitCreateCourse() {
    const title = String(state.newCourse.title || "").trim();
    if (!title) {
      notify("Укажите название курса");
      return;
    }
    const chosenTone = state.newCourse.tone || "blue";
    let groups = [];
    if (state.newCourse.accessMode === "groups") {
      const rawGroups = Array.isArray(state.newCourse.groups)
        ? state.newCourse.groups
        : String(state.newCourse.groups || "").split(",").map((x) => x.trim()).filter(Boolean);
      const draftGrp = String(state.newCourse.groupDraft || "").trim();
      groups = rawGroups.slice();
      if (draftGrp && !groups.some((x) => displayGroupName(x) === displayGroupName(draftGrp))) {
        groups.push(displayGroupName(draftGrp));
      }
    }
    const starterSteps = Array.isArray(state.newCourse.steps)
      ? state.newCourse.steps.slice()
      : buildPresetSteps(state.newCourse.preset, title);
    try {
      const res = await apiCall("/api/teacher-agent/courses", {
        method: "POST",
        body: JSON.stringify({
          title,
          subject: String(state.newCourse.subject || "").trim(),
          categoryPath: String(state.newCourse.categoryPath || "").trim(),
          description: String(state.newCourse.description || "").trim(),
          isPublished: state.newCourse.isPublished !== false,
          groups,
          templateSteps: starterSteps
        })
      });
      state.courseFormOpen = false;
      state.courseCreatorStep = 1;
      state.newCourse = defaultNewCourse();
      if (res && res.course && res.course.id) {
        setCourseTone(res.course.id, chosenTone);
        state.courseOpenId = res.course.id;
        state.activeCourseId = res.course.id;
      }
      state.courseTopicId = "";
      state.courseStepIdx = 0;
      state.courseDetailTab = "program";
      state.coursePreviewMode = false;
      state.courseMobileOpen = true;
      await refreshState();
      notify("Курс создан ✓");
    } catch (e) { notify(e.message); }
  }

  function listMoveStep(arr, idx, dir) {
    const target = idx + dir;
    if (idx < 0 || idx >= arr.length || target < 0 || target >= arr.length) return null;
    const copy = arr.slice();
    const tmp = copy[idx];
    copy[idx] = copy[target];
    copy[target] = tmp;
    return copy;
  }

  async function reorderCourseTopic(topicId, targetModId, rawInsertIdx, opts) {
    opts = opts || {};
    const cur = getActiveStudioCourse();
    if (!cur || !topicId) return;
    const steps = (cur.templateSteps || []).slice();
    const hier = normalizeCourseHierarchy(steps);
    const srcTopic = findTopicInHierarchy(hier, topicId);
    if (!srcTopic) return;
    const srcMod = hier.modules.find((m) => m.id === srcTopic.moduleId);
    const dstMod = hier.modules.find((m) => m.id === (targetModId || srcTopic.moduleId)) || srcMod;
    if (!srcMod || !dstMod) return;

    const srcIdx = srcMod.topics.findIndex((t) => t.id === topicId);
    if (srcIdx < 0) return;

    let finalIdx = Number(rawInsertIdx);
    if (!Number.isFinite(finalIdx)) finalIdx = dstMod.topics.length;
    if (!opts.isFinalIdx && srcMod.id === dstMod.id && srcIdx < finalIdx) finalIdx -= 1;
    finalIdx = Math.max(0, Math.min(srcMod.id === dstMod.id ? srcMod.topics.length - 1 : dstMod.topics.length, finalIdx));
    if (srcMod.id === dstMod.id && srcIdx === finalIdx) return;

    const movedSteps = srcTopic.steps.map((r) => Object.assign({}, r.step, {
      moduleId: dstMod.id,
      module: dstMod.title,
      moduleSubtitle: dstMod.subtitle || ""
    }));
    const [removedTopic] = srcMod.topics.splice(srcIdx, 1);
    removedTopic.steps = movedSteps.map((s, k) => ({ step: s, flatIdx: k }));
    dstMod.topics.splice(finalIdx, 0, removedTopic);

    const nextSteps = [];
    let topicSeq = 0;
    for (const mod of hier.modules) {
      for (const top of mod.topics) {
        topicSeq += 1;
        const autoNum = `№${topicSeq}`;
        const prevCode = String(top.code || "").trim();
        const nextCode = (!prevCode || /^№\d+$/.test(prevCode)) ? autoNum : prevCode;
        for (const r of top.steps) {
          const updatedStep = Object.assign({}, r.step, {
            moduleId: mod.id,
            module: mod.title,
            moduleSubtitle: mod.subtitle || "",
            topicId: top.id,
            topicCode: nextCode,
            topicTitle: top.title
          });
          if (mod.hidden) updatedStep.moduleHidden = true; else delete updatedStep.moduleHidden;
          if (top.hidden) updatedStep.topicHidden = true; else delete updatedStep.topicHidden;
          nextSteps.push(updatedStep);
        }
      }
    }

    state.collapsedMods[dstMod.id] = false;
    state.justAddedTopicId = "";
    await commitCourseSteps(cur, nextSteps, "Порядок тем обновлён ✓");
  }

  function registerCourseBuilderActions(ACTIONS) {
    ACTIONS["ta-workspace-starter"] = async () => {
      try {
        const res = await apiCall("/api/teacher-agent/workspace/starter-course", { method: "POST" });
        if (res) applyServerState(res);
        notify("Стартовый курс создан ✓");
        renderApp();
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-sdo-menu-toggle"] = () => {
      state.sdoMenuOpen = !state.sdoMenuOpen;
      if (state.sdoMenuOpen) {
        const parts = String(state.sdoPath || "").split(" / ").filter(Boolean);
        state.sdoMenuBrowsePath = parts.length > 1 ? parts.slice(0, -1).join(" / ") : "";
      } else {
        state.sdoMenuBrowsePath = "";
      }
      state.sdoSlideDir = "";
      state.sdoFormMenuOpen = false;
      renderApp();
      if (state.sdoMenuOpen && typeof setTimeout === "function" && typeof document !== "undefined" && typeof document.getElementById === "function") {
        setTimeout(() => {
          const pop = document.getElementById("cb-sdo-cat-popover");
          if (pop && typeof pop.scrollIntoView === "function") pop.scrollIntoView({ block: "nearest" });
        }, 20);
      }
    };
    ACTIONS["ta-sdo-menu-enter"] = (el) => {
      const p = String((el && el.dataset && el.dataset.path) || "").trim();
      if (!p) return;
      state.sdoMenuOpen = true;
      state.sdoMenuBrowsePath = p;
      state.sdoSlideDir = "forward";
      renderApp();
    };
    ACTIONS["ta-sdo-menu-back"] = () => {
      const parts = String(state.sdoMenuBrowsePath || "").split(" / ").filter(Boolean);
      parts.pop();
      state.sdoMenuOpen = true;
      state.sdoMenuBrowsePath = parts.join(" / ");
      state.sdoSlideDir = "back";
      renderApp();
    };
    ACTIONS["ta-sdo-select"] = (el) => {
      const p = normalizeSdoCategoryPath((el && el.dataset && el.dataset.path) || "");
      state.sdoPath = p;
      state.sdoMenuOpen = false;
      state.sdoMenuBrowsePath = "";
      state.sdoSlideDir = "";
      state.sdoInfoOpenId = "";
      renderApp();
    };
    ACTIONS["ta-sdo-course-pick"] = (el) => {
      const cid = String((el && el.dataset && el.dataset.id) || "").trim();
      const p = normalizeSdoCategoryPath((el && el.dataset && el.dataset.path) || "");
      state.sdoPath = p;
      state.sdoMenuOpen = false;
      state.courseFilterOpen = false;
      state.sdoMenuBrowsePath = "";
      state.sdoSlideDir = "";
      state.sdoInfoOpenId = "";
      if (cid) ACTIONS["ta-course-select"]({ dataset: { id: cid } });
      else renderApp();
    };
    ACTIONS["ta-sdo-crumb-go"] = (el) => {
      const p = normalizeSdoCategoryPath((el && el.dataset && el.dataset.path) || "");
      state.sdoPath = p;
      state.sdoMenuOpen = false;
      state.sdoMenuBrowsePath = "";
      state.sdoSlideDir = "";
      state.sdoInfoOpenId = "";
      ACTIONS["ta-course-back"]();
    };
    ACTIONS["ta-sdo-crumb-expand"] = (el) => {
      const wrap = el && typeof el.closest === "function" ? el.closest(".cb-sdo-crumbs-wrap") : null;
      if (!wrap) return;
      const pop = wrap.querySelector('[data-crumb-pop="1"]');
      const nav = wrap.querySelector('[data-sdo-crumbs="1"]');
      if (!pop || !nav) return;
      const wasOpen = !pop.hidden;
      closeAllSdoCrumbPops(wrap);
      if (wasOpen) {
        pop.hidden = true;
        if (typeof el.setAttribute === "function") el.setAttribute("aria-expanded", "false");
        return;
      }
      const hiddenMids = Array.from(nav.querySelectorAll('[data-crumb-mid="1"]') || []).filter((item) => item.hidden);
      if (!hiddenMids.length) {
        pop.hidden = true;
        return;
      }
      pop.innerHTML = hiddenMids.map((item) => {
        const ds = item.dataset || {};
        const label = ds.crumbLabel || "";
        const act = ds.crumbAct || "ta-sdo-crumb-go";
        const path = ds.crumbPath || "";
        return `<button type="button" class="cb-sdo-crumb-pop-item" data-a="${esc(act)}"${act === "ta-topic-close" ? "" : ` data-path="${esc(path)}"`}>${esc(label)}</button>`;
      }).join("");
      if (typeof el.getBoundingClientRect === "function" && typeof wrap.getBoundingClientRect === "function") {
        const btnRect = el.getBoundingClientRect();
        const wrapRect = wrap.getBoundingClientRect();
        const leftPx = Math.max(0, Math.min(Math.max(0, (wrapRect.width || 320) - 240), (btnRect.left || 0) - (wrapRect.left || 0)));
        pop.style.left = `${Math.round(leftPx)}px`;
      }
      pop.hidden = false;
      if (typeof el.setAttribute === "function") el.setAttribute("aria-expanded", "true");
    };
    ACTIONS["ta-sdo-form-menu-toggle"] = () => {
      state.sdoFormMenuOpen = !state.sdoFormMenuOpen;
      if (state.sdoFormMenuOpen) {
        const draft = state.courseFormOpen ? state.newCourse : state.editCourse;
        const parts = normalizeSdoCategoryPath((draft && draft.categoryPath) || "").split(" / ").filter(Boolean);
        state.sdoFormBrowsePath = parts.length > 1 ? parts.slice(0, -1).join(" / ") : "";
      } else {
        state.sdoFormBrowsePath = "";
      }
      state.sdoFormSlideDir = "";
      state.sdoMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-sdo-form-menu-enter"] = (el) => {
      const p = String((el && el.dataset && el.dataset.path) || "").trim();
      if (!p) return;
      state.sdoFormMenuOpen = true;
      state.sdoFormBrowsePath = p;
      state.sdoFormSlideDir = "forward";
      renderApp();
    };
    ACTIONS["ta-sdo-form-menu-back"] = () => {
      const parts = String(state.sdoFormBrowsePath || "").split(" / ").filter(Boolean);
      parts.pop();
      state.sdoFormMenuOpen = true;
      state.sdoFormBrowsePath = parts.join(" / ");
      state.sdoFormSlideDir = "back";
      renderApp();
    };
    ACTIONS["ta-sdo-form-select"] = (el) => {
      const p = normalizeSdoCategoryPath((el && el.dataset && el.dataset.path) || "");
      if (state.courseFormOpen) state.newCourse.categoryPath = p;
      else state.editCourse.categoryPath = p;
      state.sdoFormMenuOpen = false;
      state.sdoFormBrowsePath = "";
      state.sdoFormSlideDir = "";
      renderApp();
    };
    ACTIONS["ta-sdo-info-toggle"] = (el) => {
      const cid = String((el && el.dataset && el.dataset.id) || "");
      if (!cid) return;
      state.sdoInfoOpenId = state.sdoInfoOpenId === cid ? "" : cid;
      renderApp();
    };
    ACTIONS["ta-sdo-search-clear"] = () => {
      state.courseSearch = "";
      state.courseFilter = "all";
      state.courseCategory = "all";
      state.courseDirection = "all";
      state.courseGroup = "all";
      state.sdoPath = "";
      renderApp();
    };
    ACTIONS["ta-course-filter-open"] = () => {
      state.courseFilterOpen = true;
      state.sdoMenuOpen = false;
      state.sdoFormMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-course-filter-close"] = () => {
      state.courseFilterOpen = false;
      state.sdoMenuOpen = false;
      renderApp();
    };
    ACTIONS["ta-course-filter-reset"] = () => {
      state.courseCategory = "all";
      state.courseDirection = "all";
      state.courseGroup = "all";
      state.courseFilter = "all";
      state.sdoPath = "";
      state.sdoMenuOpen = false;
      state.sdoMenuBrowsePath = "";
      state.courseSearch = "";
      state.courseDirQ = "";
      renderApp();
    };
    ACTIONS["ta-course-search-clear"] = () => {
      state.courseSearch = "";
      renderApp();
    };
    ACTIONS["ta-course-cat"] = (el) => {
      const v = String((el && el.dataset && el.dataset.v) || "all");
      state.courseCategory = v;
      renderApp();
    };
    ACTIONS["ta-course-dir"] = (el) => {
      const v = String((el && el.dataset && el.dataset.v) || "all");
      state.courseDirection = v;
      renderApp();
    };
    ACTIONS["ta-course-dir-more"] = () => {
      state.courseDirExpanded = !state.courseDirExpanded;
      if (!state.courseDirExpanded) state.courseDirQ = "";
      renderApp();
    };
    ACTIONS["ta-course-dir-q-clear"] = () => {
      state.courseDirQ = "";
      renderApp();
    };
    ACTIONS["ta-course-group"] = (el) => {
      const v = String((el && el.dataset && el.dataset.v) || "all");
      state.courseGroup = v;
      renderApp();
    };
    ACTIONS["ta-course-filter"] = (el) => {
      const f = (el && el.dataset && el.dataset.filter) || "all";
      state.courseFilter = ["all", "published", "draft"].includes(f) ? f : "all";
      renderApp();
    };
    ACTIONS["ta-course-select"] = (el) => {
      TA.flushPendingStepAutoSave();
      const cid = (el && el.dataset && el.dataset.id) || "";
      if (!cid) return;
      const targetCourse = getAllCatalogCourses().find((c) => c.id === cid) || null;
      state.courseOpenId = cid;
      state.activeCourseId = cid;
      state.courseFormOpen = false;
      state.courseTopicId = "";
      state.courseStepIdx = 0;
      state.courseTopicMode = "edit";
      state.courseTopicDrawerOpen = false;
      state.courseTopicSearch = "";
      state.editingModId = "";
      state.editingTopicId = "";
      state.stepAddMenuOpen = false;
      resetTransientStepUiState();
      state.courseMobileOpen = true;
      state.coursePreviewMode = !isCourseEditable(targetCourse);
      state.previewLessonIdx = 0;
      state.courseDetailTab = "program";
      state.editCourseOpen = false;
      state.deleteConfirmCourseId = "";
      state.previewStepIdx = -1;
      state.editingStepIdx = -1;
      state.stepFormOpen = false;
      state.matFormOpen = false;
      renderApp();
    };
    ACTIONS["ta-course-back"] = () => {
      TA.flushPendingStepAutoSave();
      state.courseOpenId = "";
      state.courseTopicId = "";
      state.courseTopicDrawerOpen = false;
      state.editingModId = "";
      state.stepAddMenuOpen = false;
      resetTransientStepUiState();
      state.coursePreviewMode = false;
      state.courseMobileOpen = false;
      state.deleteConfirmCourseId = "";
      state.editingStepIdx = -1;
      state.stepFormOpen = false;
      state.matFormOpen = false;
      renderApp();
    };
    ACTIONS["ta-course-mobile-back"] = ACTIONS["ta-course-back"];
    ACTIONS["ta-course-student-preview"] = () => {
      const cur = getActiveStudioCourse();
      if (!isCourseEditable(cur)) return;
      TA.flushPendingStepAutoSave();
      state.coursePreviewMode = !state.coursePreviewMode;
      if (state.coursePreviewMode && state.courseTopicId) {
        const visHier = cur ? filterVisibleHierarchy(normalizeCourseHierarchy(cur.templateSteps || [])) : null;
        if (!visHier || !findTopicInHierarchy(visHier, state.courseTopicId)) {
          state.courseTopicId = "";
        }
      }
      state.previewLessonIdx = 0;
      state.courseTopicDrawerOpen = false;
      state.stepAddMenuOpen = false;
      state.stepKindMenuIdx = -1;
      state.mdPopover = "";
      renderApp();
    };
    ACTIONS["ta-preview-progress-reset"] = () => {
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const cid = String(cur.id || "__draft__");
      const prefix = cid + "::";
      if (state.previewDoneMap && typeof state.previewDoneMap === "object") {
        for (const k of Object.keys(state.previewDoneMap)) {
          if (k.indexOf(prefix) === 0) delete state.previewDoneMap[k];
        }
      }
      for (const [idx, s] of (cur.templateSteps || []).entries()) {
        delete state.previewAttempts[stepPreviewKey(s, idx)];
      }
      delete state.previewAttempts.__live__;
      if (typeof TA.saveStoredPreviewDone === "function") {
        TA.saveStoredPreviewDone(state.previewDoneMap, state.lastUserId);
      }
      notify("Прогресс предпросмотра сброшен");
      renderApp();
    };
    ACTIONS["ta-student-step"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.idx);
      const cur = getActiveStudioCourse();
      const total = cur && Array.isArray(cur.templateSteps) ? cur.templateSteps.length : 0;
      if (Number.isInteger(idx) && total > 0) {
        state.previewLessonIdx = Math.max(0, Math.min(total - 1, idx));
        renderApp();
      }
    };
    ACTIONS["ta-course-quick-publish"] = async (el) => {
      const cid = (el && el.dataset && el.dataset.id) || state.courseOpenId || state.activeCourseId;
      const cur = (state.data.courses || []).find((c) => c.id === cid);
      if (!cur) return;
      const nextPub = cur.isPublished === false;
      try {
        await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}`, {
          method: "PATCH",
          body: JSON.stringify({ isPublished: nextPub })
        });
        await refreshState();
        notify(nextPub ? "Курс опубликован ✓" : "Переведён в черновики");
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-course-detail-tab"] = (el) => {
      const next = el && el.dataset ? el.dataset.tab : "program";
      state.courseDetailTab = (next === "materials" || next === "settings") ? next : "program";
      state.courseTopicId = "";
      state.deleteConfirmCourseId = "";
      renderApp();
    };
    ACTIONS["ta-course-form-toggle"] = () => {
      state.courseFormOpen = !state.courseFormOpen;
      state.courseCreatorStep = 1;
      state.courseTopicId = "";
      state.courseStepIdx = 0;
      state.courseTopicMode = "edit";
      state.courseTopicDrawerOpen = false;
      state.courseDetailTab = "program";
      state.coursePreviewMode = false;
      state.editingModId = "";
      state.stepAddMenuOpen = false;
      resetTransientStepUiState();
      state.editingStepIdx = -1;
      if (state.courseFormOpen) {
        state.newCourse = defaultNewCourse();
        if (state.sdoPath) state.newCourse.categoryPath = state.sdoPath;
      }
      renderApp();
    };
    ACTIONS["ta-nc-step"] = (el) => {
      const s = Number(el && el.dataset && el.dataset.step);
      state.courseCreatorStep = s === 2 ? 2 : 1;
      state.courseDetailTab = s === 2 ? "settings" : "program";
      state.courseTopicId = "";
      renderApp();
    };
    ACTIONS["ta-nc-submit"] = () => { submitCreateCourse(); };
    ACTIONS["ta-nc-tone"] = (el) => {
      const t = (el && el.dataset && el.dataset.tone) || "blue";
      if (COURSE_TONES.some((x) => x.id === t)) state.newCourse.tone = t;
      renderApp();
    };
    ACTIONS["ta-nc-access"] = (el) => {
      state.newCourse.accessMode = (el && el.dataset && el.dataset.mode) === "groups" ? "groups" : "invite";
      renderApp();
    };
    ACTIONS["ta-nc-subject-pick"] = (el) => {
      state.newCourse.subject = (el && el.dataset && el.dataset.subject) || "";
      renderApp();
    };
    ACTIONS["ta-nc-preset"] = (el) => {
      const p = (el && el.dataset && el.dataset.preset) || "module";
      if (COURSE_PRESETS.some((x) => x.id === p)) {
        state.newCourse.preset = p;
        state.newCourse.steps = buildPresetSteps(p, state.newCourse.title);
        state.courseTopicId = "";
        state.editingStepIdx = -1;
      }
      renderApp();
    };
    ACTIONS["ta-nc-publish-toggle"] = () => {
      state.newCourse.isPublished = !state.newCourse.isPublished;
      renderApp();
    };
    ACTIONS["ta-nc-group-toggle"] = (el) => {
      const g = (el && el.dataset && el.dataset.group) || "";
      state.newCourse.groups = toggleGroupInList(state.newCourse.groups, g);
      renderApp();
    };
    ACTIONS["ta-nc-group-add"] = () => {
      const val = String(state.newCourse.groupDraft || "").trim();
      if (!val) return;
      const disp = displayGroupName(val);
      const curG = Array.isArray(state.newCourse.groups) ? state.newCourse.groups : [];
      if (!curG.some((x) => displayGroupName(x) === disp)) curG.push(disp);
      state.newCourse.groups = curG;
      state.newCourse.groupDraft = "";
      state.groupPickerOpen = "nc";
      renderApp();
    };
    ACTIONS["ta-nc-group-menu-toggle"] = () => {
      state.groupPickerOpen = state.groupPickerOpen === "nc" ? "" : "nc";
      renderApp();
    };
    ACTIONS["ta-nc-group-menu-close"] = () => {
      state.groupPickerOpen = "";
      renderApp();
    };
    ACTIONS["ta-nc-group-select-all"] = () => {
      const matches = filterGroupSuggestions(state.newCourse.groupDraft, state.newCourse.groups);
      const curG = Array.isArray(state.newCourse.groups) ? [...state.newCourse.groups] : [];
      matches.forEach((m) => {
        const disp = displayGroupName(m.code);
        if (disp && !curG.some((x) => displayGroupName(x) === disp)) curG.push(disp);
      });
      state.newCourse.groups = curG;
      state.newCourse.groupDraft = "";
      state.groupPickerOpen = "nc";
      renderApp();
    };
    ACTIONS["ta-nc-group-clear-all"] = () => {
      state.newCourse.groups = [];
      state.groupPickerOpen = "nc";
      renderApp();
    };
    ACTIONS["ta-ec-subject-pick"] = (el) => {
      state.editCourse.subject = (el && el.dataset && el.dataset.subject) || "";
      renderApp();
    };
    ACTIONS["ta-ec-tone"] = (el) => {
      const t = (el && el.dataset && el.dataset.tone) || "blue";
      if (COURSE_TONES.some((x) => x.id === t)) state.editCourse.tone = t;
      renderApp();
    };
    ACTIONS["ta-ec-publish-toggle"] = () => {
      state.editCourse.isPublished = !state.editCourse.isPublished;
      renderApp();
    };
    ACTIONS["ta-ec-group-toggle"] = (el) => {
      const g = (el && el.dataset && el.dataset.group) || "";
      state.editCourse.groups = toggleGroupInList(state.editCourse.groups, g);
      renderApp();
    };
    ACTIONS["ta-ec-group-add"] = () => {
      const val = String(state.editCourse.groupDraft || "").trim();
      if (!val) return;
      const disp = displayGroupName(val);
      const curG = Array.isArray(state.editCourse.groups) ? state.editCourse.groups : [];
      if (!curG.some((x) => displayGroupName(x) === disp)) curG.push(disp);
      state.editCourse.groups = curG;
      state.editCourse.groupDraft = "";
      state.groupPickerOpen = "ec";
      renderApp();
    };
    ACTIONS["ta-ec-group-menu-toggle"] = () => {
      state.groupPickerOpen = state.groupPickerOpen === "ec" ? "" : "ec";
      renderApp();
    };
    ACTIONS["ta-ec-group-menu-close"] = () => {
      state.groupPickerOpen = "";
      renderApp();
    };
    ACTIONS["ta-ec-group-select-all"] = () => {
      const matches = filterGroupSuggestions(state.editCourse.groupDraft, state.editCourse.groups);
      const curG = Array.isArray(state.editCourse.groups) ? [...state.editCourse.groups] : [];
      matches.forEach((m) => {
        const disp = displayGroupName(m.code);
        if (disp && !curG.some((x) => displayGroupName(x) === disp)) curG.push(disp);
      });
      state.editCourse.groups = curG;
      state.editCourse.groupDraft = "";
      state.groupPickerOpen = "ec";
      renderApp();
    };
    ACTIONS["ta-ec-group-clear-all"] = () => {
      state.editCourse.groups = [];
      state.groupPickerOpen = "ec";
      renderApp();
    };
    ACTIONS["ta-course-edit-toggle"] = (el) => {
      const cid = el.dataset.id || state.activeCourseId;
      const c = (state.data.courses || []).find((x) => x.id === cid);
      if (c) {
        state.editCourse = {
          _courseId: c.id,
          code: c.code || "",
          title: c.title || "",
          subject: c.subject || "",
          tone: courseToneId(c),
          groups: courseDisplayGroups(c),
          groupDraft: "",
          description: c.description || "",
          isPublished: c.isPublished !== false
        };
      }
      state.courseOpenId = cid || state.courseOpenId;
      state.courseDetailTab = "settings";
      state.editCourseOpen = !state.editCourseOpen;
      renderApp();
    };
    ACTIONS["ta-course-delete-ask"] = (el) => {
      const cid = el.dataset.id || "";
      state.deleteConfirmCourseId = state.deleteConfirmCourseId === cid ? "" : cid;
      renderApp();
    };
    ACTIONS["ta-course-delete-confirm"] = async (el) => {
      const cid = el.dataset.id || "";
      if (!cid) return;
      try {
        await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}`, { method: "DELETE" });
        state.deleteConfirmCourseId = "";
        state.editCourseOpen = false;
        state.courseOpenId = "";
        state.coursePreviewMode = false;
        state.courseMobileOpen = false;
        state.courseDetailTab = "program";
        await refreshState();
        notify("Курс удалён ✓");
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-copy-invite"] = (el) => {
      const code = el.dataset.code || "";
      if (!code) return;
      try {
        if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(code);
        }
      } catch (e) { /* игнор */ }
      notify(`Код ${code} скопирован ✓`);
    };
    ACTIONS["ta-regen-invite"] = async (el) => {
      const cid = el.dataset.id || state.courseOpenId || state.activeCourseId;
      try {
        await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}/invite-code/regenerate`, { method: "POST" });
        await refreshState();
        notify("Код курса обновлён ✓");
      } catch (e) { notify(e.message); }
    };
    ACTIONS["ta-mod-toggle"] = (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || "";
      if (!modId) return;
      state.collapsedMods = state.collapsedMods || {};
      state.collapsedMods[modId] = !state.collapsedMods[modId];
      renderApp();
    };
    let _modPulseTimer = null;
    let _topicPulseTimer = null;

    ACTIONS["ta-mod-add"] = async () => {
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const steps = (cur.templateSteps || []).slice();
      const hier = normalizeCourseHierarchy(steps);
      const nextTopNum = hier.topics.length + 1;
      const modId = `mod-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`;
      const modTitle = "";
      const topId = `top-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`;
      const topCode = `№${nextTopNum}`;
      const topTitle = "";
      steps.push(createEmptyStepForKind("theory", {
        moduleId: modId,
        module: modTitle,
        moduleSubtitle: "",
        topicId: topId,
        topicCode: topCode,
        topicTitle: topTitle
      }));
      state.collapsedMods[modId] = false;
      state.editingModId = "";
      state.editingTopicId = "";
      state.justAddedModId = modId;
      state.justAddedTopicId = topId;
      if (_modPulseTimer) clearTimeout(_modPulseTimer);
      _modPulseTimer = setTimeout(() => {
        if (state.justAddedModId === modId) state.justAddedModId = "";
        if (state.justAddedTopicId === topId) state.justAddedTopicId = "";
        renderApp();
      }, 850);
      await commitCourseSteps(cur, steps, "Модуль добавлен ✓");
    };
    ACTIONS["ta-mod-edit-open"] = (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || "";
      if (!modId || state.editingModId === modId) {
        state.editingModId = "";
        renderApp();
        return;
      }
      const cur = getActiveStudioCourse();
      const hier = normalizeCourseHierarchy((cur && cur.templateSteps) || []);
      const mod = hier.modules.find((m) => m.id === modId);
      state.editingTopicId = "";
      state.editingModId = modId;
      state.modEditDraft = { title: (mod && mod.title) || "", subtitle: (mod && mod.subtitle) || "" };
      renderApp();
      if (typeof setTimeout === "function" && typeof document !== "undefined") {
        setTimeout(() => {
          const inp = document.getElementById("cb-inline-mod-title");
          if (inp && typeof inp.focus === "function") {
            inp.focus();
            if (typeof inp.select === "function") inp.select();
          }
        }, 0);
      }
    };
    ACTIONS["ta-mod-edit-save"] = async (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || state.editingModId;
      const cur = getActiveStudioCourse();
      if (!cur || !modId) return;
      const nextTitle = stripModulePrefix(state.modEditDraft.title);
      const nextSub = String(state.modEditDraft.subtitle || "").trim();
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const mod = hier.modules.find((m) => m.id === modId);
      if (!mod) return;
      const flatSet = new Set();
      mod.topics.forEach((t) => t.steps.forEach((r) => flatSet.add(r.flatIdx)));
      const nextSteps = (cur.templateSteps || []).map((s, i) => (flatSet.has(i) ? Object.assign({}, s, { moduleId: mod.id, module: nextTitle, moduleSubtitle: nextSub }) : s));
      state.editingModId = "";
      await commitCourseSteps(cur, nextSteps, "Модуль обновлён ✓");
    };
    ACTIONS["ta-mod-delete"] = async (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || state.editingModId;
      const cur = getActiveStudioCourse();
      if (!cur || !modId) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const mod = hier.modules.find((m) => m.id === modId);
      if (!mod) return;
      const flatSet = new Set();
      const topSet = new Set();
      mod.topics.forEach((t) => {
        topSet.add(t.id);
        t.steps.forEach((r) => flatSet.add(r.flatIdx));
      });
      const nextSteps = (cur.templateSteps || []).filter((_, i) => !flatSet.has(i));
      if (topSet.has(state.courseTopicId)) {
        state.courseTopicId = "";
        state.editingStepIdx = -1;
      }
      if (topSet.has(state.editingTopicId)) {
        state.editingTopicId = "";
      }
      state.editingModId = "";
      await commitCourseSteps(cur, nextSteps, "Модуль удалён");
    };
    ACTIONS["ta-mod-toggle-hide"] = async (el) => {
      TA.flushPendingStepAutoSave();
      const modId = (el && el.dataset && el.dataset.mod) || "";
      const cur = getActiveStudioCourse();
      if (!cur || !modId) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const mod = hier.modules.find((m) => m.id === modId);
      if (!mod) return;
      const nextHidden = !mod.hidden;
      const flatSet = new Set();
      mod.topics.forEach((t) => t.steps.forEach((r) => flatSet.add(r.flatIdx)));
      const nextSteps = (cur.templateSteps || []).map((s, i) => {
        if (!flatSet.has(i)) return s;
        const copy = Object.assign({}, s);
        if (nextHidden) copy.moduleHidden = true;
        else delete copy.moduleHidden;
        return copy;
      });
      if (state.newStep && state.newStep.moduleId === mod.id) {
        state.newStep.moduleHidden = nextHidden;
        if (state.newStep.presetStep) {
          if (nextHidden) state.newStep.presetStep.moduleHidden = true;
          else delete state.newStep.presetStep.moduleHidden;
        }
      }
      await commitCourseSteps(cur, nextSteps, nextHidden ? "Модуль скрыт от участников" : "Модуль снова виден участникам ✓");
    };
    ACTIONS["ta-mod-export-pptx"] = async (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || "";
      if (modId) await exportCourseScopePptx("module", modId);
    };
    ACTIONS["ta-topic-export-pptx"] = async (el) => {
      const tid = (el && el.dataset && el.dataset.topicId) || state.courseTopicId || "";
      if (tid) await exportCourseScopePptx("topic", tid);
    };
    ACTIONS["ta-mod-export-pdf"] = async (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || "";
      if (modId) await exportCourseScopePdf("module", modId);
    };
    ACTIONS["ta-topic-export-pdf"] = async (el) => {
      const tid = (el && el.dataset && el.dataset.topicId) || state.courseTopicId || "";
      if (tid) await exportCourseScopePdf("topic", tid);
    };
    ACTIONS["ta-topic-add"] = async (el) => {
      const modId = (el && el.dataset && el.dataset.mod) || "";
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const steps = (cur.templateSteps || []).slice();
      const hier = normalizeCourseHierarchy(steps);
      const mod = hier.modules.find((m) => m.id === modId) || hier.modules[0];
      if (!mod) return;
      const nextTopNum = hier.topics.length + 1;
      const topId = `top-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`;
      const topCode = `№${nextTopNum}`;
      const topTitle = "";
      const newStep = createEmptyStepForKind("theory", {
        moduleId: mod.id,
        module: mod.title,
        moduleSubtitle: mod.subtitle,
        moduleHidden: Boolean(mod.hidden),
        topicId: topId,
        topicCode: topCode,
        topicTitle: topTitle
      });
      let insertAt = steps.length;
      if (mod.topics.length) {
        const lastTopic = mod.topics[mod.topics.length - 1];
        if (lastTopic.steps.length) insertAt = lastTopic.steps[lastTopic.steps.length - 1].flatIdx + 1;
      }
      steps.splice(insertAt, 0, newStep);
      state.collapsedMods[mod.id] = false;
      state.justAddedTopicId = topId;
      if (_topicPulseTimer) clearTimeout(_topicPulseTimer);
      _topicPulseTimer = setTimeout(() => {
        if (state.justAddedTopicId === topId) state.justAddedTopicId = "";
        renderApp();
      }, 850);
      await commitCourseSteps(cur, steps, "Тема добавлена ✓");
    };
    ACTIONS["ta-topic-open"] = (el) => {
      TA.flushPendingStepAutoSave();
      const tid = (el && el.dataset && el.dataset.topicId) || "";
      const cur = getActiveStudioCourse();
      if (!cur || !tid) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, tid);
      if (!topic) return;
      state.editingTopicId = "";
      state.editingModId = "";
      state.courseTopicId = topic.id;
      state.courseStepIdx = 0;
      state.courseTopicDrawerOpen = false;
      state.stepAddMenuOpen = false;
      resetTransientStepUiState();
      syncStepEditorForTopicStep(topic, 0);
      renderApp();
      if (!topic.title && typeof setTimeout === "function" && typeof document !== "undefined" && typeof document.querySelector === "function") {
        setTimeout(() => {
          const inp = document.querySelector(".cb-topic-title-inp");
          if (inp && typeof inp.focus === "function") inp.focus();
        }, 0);
      }
    };
    ACTIONS["ta-topic-edit-open"] = (el) => {
      const tid = (el && el.dataset && el.dataset.topicId) || "";
      if (!tid || state.editingTopicId === tid) {
        state.editingTopicId = "";
        renderApp();
        return;
      }
      const cur = getActiveStudioCourse();
      const hier = normalizeCourseHierarchy((cur && cur.templateSteps) || []);
      const topic = findTopicInHierarchy(hier, tid);
      if (!topic) return;
      state.editingModId = "";
      state.editingTopicId = tid;
      state.topicEditDraft = { code: topic.code || "", title: topic.title || "" };
      renderApp();
      if (typeof setTimeout === "function" && typeof document !== "undefined") {
        setTimeout(() => {
          const inp = document.getElementById("cb-inline-topic-title");
          if (inp && typeof inp.focus === "function") {
            inp.focus();
            if (typeof inp.select === "function") inp.select();
          }
        }, 0);
      }
    };
    ACTIONS["ta-topic-edit-save"] = async (el) => {
      const tid = (el && el.dataset && el.dataset.topicId) || state.editingTopicId;
      const cur = getActiveStudioCourse();
      if (!cur || !tid) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, tid);
      if (!topic) return;
      const draft = state.topicEditDraft || {};
      const nextTitle = String(draft.title || "").trim();
      const nextCode = String(draft.code || "").trim() || topic.code;
      const flatSet = new Set(topic.steps.map((r) => r.flatIdx));
      const nextSteps = (cur.templateSteps || []).map((s, i) => (
        flatSet.has(i) ? Object.assign({}, s, { topicId: topic.id, topicTitle: nextTitle, topicCode: nextCode }) : s
      ));
      state.editingTopicId = "";
      await commitCourseSteps(cur, nextSteps, "Название темы сохранено ✓");
    };
    ACTIONS["ta-topic-close"] = () => {
      TA.flushPendingStepAutoSave();
      markCurrentPreviewTheoryViewed();
      state.courseTopicId = "";
      state.courseTopicDrawerOpen = false;
      state.stepAddMenuOpen = false;
      resetTransientStepUiState();
      state.editingStepIdx = -1;
      renderApp();
    };
    ACTIONS["ta-topic-drawer-toggle"] = () => {
      state.courseTopicDrawerOpen = !state.courseTopicDrawerOpen;
      renderApp();
    };
    ACTIONS["ta-topic-mode"] = (el) => {
      TA.flushPendingStepAutoSave();
      state.courseTopicMode = (el && el.dataset && el.dataset.mode) === "preview" ? "preview" : "edit";
      state.stepAddMenuOpen = false;
      state.stepKindMenuIdx = -1;
      state.mdPopover = "";
      renderApp();
    };
    ACTIONS["ta-topic-meta-save"] = async () => {
      TA.flushPendingStepAutoSave();
      const cur = getActiveStudioCourse();
      if (!cur || !state.courseTopicId) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic) return;
      const nextTitle = String(state.topicTitleDraft || "").trim();
      const nextCode = String(state.topicCodeDraft || "").trim() || topic.code;
      const flatSet = new Set(topic.steps.map((r) => r.flatIdx));
      const nextSteps = (cur.templateSteps || []).map((s, i) => (flatSet.has(i) ? Object.assign({}, s, { topicId: topic.id, topicTitle: nextTitle, topicCode: nextCode }) : s));
      if (state.newStep) {
        state.newStep.topicTitle = nextTitle;
        state.newStep.topicCode = nextCode;
        if (state.newStep.presetStep) {
          state.newStep.presetStep.topicTitle = nextTitle;
          state.newStep.presetStep.topicCode = nextCode;
        }
      }
      await commitCourseSteps(cur, nextSteps, "Название темы сохранено ✓");
    };
    ACTIONS["ta-topic-toggle-hide"] = async (el) => {
      TA.flushPendingStepAutoSave();
      const tid = (el && el.dataset && el.dataset.topicId) || state.courseTopicId;
      const cur = getActiveStudioCourse();
      if (!cur || !tid) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, tid);
      if (!topic) return;
      const nextHidden = !topic.hidden;
      const flatSet = new Set(topic.steps.map((r) => r.flatIdx));
      const nextSteps = (cur.templateSteps || []).map((s, i) => {
        if (!flatSet.has(i)) return s;
        const copy = Object.assign({}, s);
        if (nextHidden) copy.topicHidden = true;
        else delete copy.topicHidden;
        return copy;
      });
      if (state.newStep && state.newStep.topicId === topic.id) {
        state.newStep.topicHidden = nextHidden;
        if (state.newStep.presetStep) {
          if (nextHidden) state.newStep.presetStep.topicHidden = true;
          else delete state.newStep.presetStep.topicHidden;
        }
      }
      const msg = nextHidden
        ? "Тема скрыта от участников"
        : (topic.moduleHidden ? "Тема открыта (модуль пока скрыт целиком)" : "Тема снова видна участникам ✓");
      await commitCourseSteps(cur, nextSteps, msg);
    };
    ACTIONS["ta-topic-delete"] = async (el) => {
      TA.cancelPendingStepAutoSave();
      const tid = (el && el.dataset && el.dataset.topicId) || state.courseTopicId;
      const cur = getActiveStudioCourse();
      if (!cur || !tid) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, tid);
      if (!topic) return;
      const flatSet = new Set(topic.steps.map((r) => r.flatIdx));
      const nextSteps = (cur.templateSteps || []).filter((_, i) => !flatSet.has(i));
      if (state.courseTopicId === tid) {
        state.courseTopicId = "";
        state.editingStepIdx = -1;
      }
      if (state.editingTopicId === tid) state.editingTopicId = "";
      state.stepSaveStatus = "idle";
      await commitCourseSteps(cur, nextSteps, "Тема удалена");
    };
    ACTIONS["ta-topic-step-pick"] = (el) => {
      TA.flushPendingStepAutoSave();
      const idx = Number(el && el.dataset && el.dataset.idx);
      const cur = getActiveStudioCourse();
      if (!cur || !Number.isInteger(idx)) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic) return;
      if (idx !== state.courseStepIdx) {
        markCurrentPreviewTheoryViewed();
      }
      resetTransientStepUiState();
      syncStepEditorForTopicStep(topic, idx);
      renderApp();
    };
    ACTIONS["ta-topic-step-prev"] = () => {
      TA.flushPendingStepAutoSave();
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const rawHier = normalizeCourseHierarchy(cur.templateSteps || []);
      const hier = state.coursePreviewMode ? filterVisibleHierarchy(rawHier) : rawHier;
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic) return;
      const nav = resolveTopicNavContext(hier, topic, state.courseStepIdx);
      if (nav.hasPrevStep) {
        markCurrentPreviewTheoryViewed();
        resetTransientStepUiState();
        syncStepEditorForTopicStep(topic, state.courseStepIdx - 1);
        renderApp();
      } else if (nav.prevTopic) {
        markCurrentPreviewTheoryViewed();
        delete state.previewAttempts.__live__;
        resetTransientStepUiState();
        state.courseTopicId = nav.prevTopic.id;
        const lastIdx = Math.max(0, (nav.prevTopic.steps || []).length - 1);
        syncStepEditorForTopicStep(nav.prevTopic, lastIdx);
        renderApp();
      }
    };
    ACTIONS["ta-topic-step-next"] = () => {
      TA.flushPendingStepAutoSave();
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const rawHier = normalizeCourseHierarchy(cur.templateSteps || []);
      const hier = state.coursePreviewMode ? filterVisibleHierarchy(rawHier) : rawHier;
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic) return;
      const nav = resolveTopicNavContext(hier, topic, state.courseStepIdx);
      markCurrentPreviewTheoryViewed();
      state.stepKindMenuIdx = -1;
      state.stepSaveStatus = "idle";
      state.mdPopover = "";
      if (nav.hasNextStep) {
        delete state.previewAttempts.__live__;
        syncStepEditorForTopicStep(topic, state.courseStepIdx + 1);
        renderApp();
      } else if (nav.nextTopic) {
        delete state.previewAttempts.__live__;
        resetTransientStepUiState();
        state.courseTopicId = nav.nextTopic.id;
        syncStepEditorForTopicStep(nav.nextTopic, 0);
        if (nav.nextCrossesModule) {
          notify(`Модуль ${nav.nextTopic.moduleNumber}: ${nav.nextTopic.title || "Первая тема"}`);
        }
        renderApp();
        if (typeof window !== "undefined" && typeof window.scrollTo === "function") {
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
      } else {
        notify("Это последний шаг курса ✓");
        renderApp();
      }
    };
    ACTIONS["ta-topic-step-add-toggle"] = () => {
      state.stepAddMenuOpen = !state.stepAddMenuOpen;
      if (state.stepAddMenuOpen) state.stepKindMenuIdx = -1;
      renderApp();
    };
    ACTIONS["ta-topic-step-create"] = async (el) => {
      TA.cancelPendingStepAutoSave();
      const kind = (el && el.dataset && el.dataset.kind) || "theory";
      const qtype = (el && el.dataset && el.dataset.qtype) || "";
      const cur = getActiveStudioCourse();
      if (!cur) return;
      const steps = (cur.templateSteps || []).slice();
      const hier = normalizeCourseHierarchy(steps);
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic) return;
      const modObj = hier.modules.find((m) => m.id === topic.moduleId);
      const newStep = createEmptyStepForKind(kind, {
        moduleId: topic.moduleId,
        module: topic.moduleTitle,
        moduleSubtitle: (modObj && modObj.subtitle) || "",
        moduleHidden: Boolean(modObj && modObj.hidden),
        topicId: topic.id,
        topicCode: topic.code,
        topicTitle: topic.title,
        topicHidden: Boolean(topic.hidden)
      }, qtype);
      const insertAt = topic.steps.length ? (topic.steps[topic.steps.length - 1].flatIdx + 1) : steps.length;
      steps.splice(insertAt, 0, newStep);
      state.courseStepIdx = topic.steps.length;
      state.stepAddMenuOpen = false;
      TA.triggerJustAddedHighlight(newStep.id || "");
      state.editingStepIdx = insertAt;
      delete state.previewAttempts.__live__;
      loadStepIntoEditor(newStep, insertAt, { openLegacyForm: false });
      await commitCourseSteps(cur, steps, "Шаг добавлен ✓");
      if (typeof document !== "undefined" && typeof document.querySelector === "function") {
        const addedEl = document.querySelector(".cb-step-pill-edit.is-just-added");
        if (addedEl && typeof addedEl.scrollIntoView === "function") {
          addedEl.scrollIntoView({ behavior: "smooth", inline: "nearest", block: "nearest" });
        }
      }
    };
    ACTIONS["ta-topic-step-reorder"] = async (el) => {
      const fromIdx = Number(el && el.dataset && el.dataset.from);
      const toIdx = Number(el && el.dataset && el.dataset.to);
      await TA.reorderTopicSteps(fromIdx, toIdx);
    };
    ACTIONS["ta-topic-step-delete"] = async (el) => {
      TA.cancelPendingStepAutoSave();
      const idx = Number(el && el.dataset && el.dataset.idx);
      const cur = getActiveStudioCourse();
      if (!cur || !Number.isInteger(idx)) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic || !topic.steps[idx]) return;
      const rmFlat = topic.steps[idx].flatIdx;
      const steps = (cur.templateSteps || []).filter((_, i) => i !== rmFlat);
      const nextIdx = Math.max(0, Math.min(idx, topic.steps.length - 2));
      state.courseStepIdx = nextIdx;
      state.editingStepIdx = -1;
      state.stepKindMenuIdx = -1;
      state.stepSaveStatus = "idle";
      state.codeEditorRun = null;
      await commitCourseSteps(cur, steps, "Шаг удалён");
    };
    ACTIONS["ta-ns-bullet-add"] = () => {
      if (!Array.isArray(state.newStep.bullets)) state.newStep.bullets = [];
      if (state.newStep.bullets.length < 12) state.newStep.bullets.push("");
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-bullet-del"] = (el) => {
      const bi = Number(el && el.dataset && el.dataset.bulletIdx);
      if (!Number.isInteger(bi) || !Array.isArray(state.newStep.bullets) || state.newStep.bullets.length <= 1) return;
      state.newStep.bullets.splice(bi, 1);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-callout-toggle"] = () => {
      state.newStep.calloutEnabled = !state.newStep.calloutEnabled;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-bullets-toggle"] = () => {
      state.newStep.bulletsEnabled = !state.newStep.bulletsEnabled;
      if (state.newStep.bulletsEnabled && (!Array.isArray(state.newStep.bullets) || !state.newStep.bullets.length)) {
        state.newStep.bullets = [""];
      }
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-video-toggle"] = () => {
      state.newStep.videoEnabled = !state.newStep.videoEnabled;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-solution-toggle"] = () => {
      state.newStep.solutionEnabled = !state.newStep.solutionEnabled;
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-explain-toggle"] = () => {
      state.newStep.explainEnabled = !state.newStep.explainEnabled;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-md-fmt"] = (el) => {
      TA.applyMarkdownFormat((el && el.dataset && el.dataset.fmt) || "bold");
    };
    ACTIONS["ta-md-source-toggle"] = () => {
      state.mdSourceMode = !state.mdSourceMode;
      state.mdPopover = "";
      renderApp();
      if (state.mdSourceMode && typeof TA.syncAllMdTextareas === "function") TA.syncAllMdTextareas();
    };
    ACTIONS["ta-md-popover"] = (el) => {
      const pop = (el && el.dataset && el.dataset.pop) || "";
      const next = state.mdPopover === pop ? "" : pop;
      state.mdPopover = next;
      const wrap = typeof document !== "undefined" ? document.querySelector("#cb-lesson-form .cb-md-toolbar-wrap") : null;
      if (wrap && typeof wrap.querySelectorAll === "function") {
        wrap.querySelectorAll("[data-pop-panel]").forEach((p) => {
          p.hidden = p.dataset.popPanel !== next;
        });
        wrap.querySelectorAll("[data-a='ta-md-popover']").forEach((b) => {
          const on = b.dataset.pop === next;
          b.classList.toggle("is-on", on);
          b.setAttribute("aria-expanded", on ? "true" : "false");
        });
        if (typeof TA.updateMdToolbarActiveState === "function") TA.updateMdToolbarActiveState();
        return;
      }
      renderApp();
    };
    ACTIONS["ta-md-heading"] = (el) => {
      TA.closeMdPopoversDom();
      const lvl = Number(el && el.dataset && el.dataset.level);
      TA.applyMarkdownFormat("heading", Number.isInteger(lvl) ? lvl : 2);
    };
    ACTIONS["ta-md-fold-toggle"] = (el) => {
      if (typeof TA.toggleObsidianHeadingFold === "function") TA.toggleObsidianHeadingFold(el);
    };
    ACTIONS["ta-md-fold-all"] = (el) => {
      TA.closeMdPopoversDom();
      if (typeof TA.setAllObsidianFolds === "function") {
        TA.setAllObsidianFolds(String((el && el.dataset && el.dataset.fold) || "1") === "1");
      }
    };
    ACTIONS["ta-md-color"] = (el) => {
      TA.closeMdPopoversDom();
      TA.applyMarkdownFormat("color", (el && el.dataset && el.dataset.color) || "blue");
    };
    ACTIONS["ta-md-bg"] = (el) => {
      TA.closeMdPopoversDom();
      TA.applyMarkdownFormat("bg", (el && el.dataset && el.dataset.bg) || "yellow");
    };
    ACTIONS["ta-tbl-add-row"] = (el) => TA.mutateLiveTable(el, "add-row");
    ACTIONS["ta-tbl-add-col"] = (el) => TA.mutateLiveTable(el, "add-col");
    ACTIONS["ta-tbl-del-row"] = (el) => TA.mutateLiveTable(el, "del-row");
    ACTIONS["ta-tbl-del-col"] = (el) => TA.mutateLiveTable(el, "del-col");
    ACTIONS["ta-tbl-del"] = (el) => TA.mutateLiveTable(el, "del");
    ACTIONS["ta-img-size"] = (el) => TA.mutateLiveImage(el, "size");
    ACTIONS["ta-img-align"] = (el) => TA.mutateLiveImage(el, "align");
    ACTIONS["ta-img-del"] = (el) => TA.mutateLiveImage(el, "del");
    ACTIONS["ta-file-del"] = (el) => TA.mutateLiveFile(el, "del");
    ACTIONS["ta-md-code-copy"] = (el) => {
      if (typeof TA.copyObsidianCodeBlock === "function") TA.copyObsidianCodeBlock(el);
    };
    ACTIONS["ta-md-code-del"] = (el) => {
      if (typeof TA.deleteObsidianCodeBlock === "function") TA.deleteObsidianCodeBlock(el);
    };
    ACTIONS["ta-ns-callout-tone"] = (el) => {
      state.newStep.calloutTone = (el && el.dataset && el.dataset.tone) === "warn" ? "warn" : "accent";
      TA.scheduleStepAutoSave(true);
      renderApp();
    };

    ACTIONS["ta-step-kind-menu"] = (el) => {
      TA.flushPendingStepAutoSave();
      const idx = Number(el && el.dataset && el.dataset.idx);
      const cur = getActiveStudioCourse();
      if (!cur || !Number.isInteger(idx)) return;
      const hier = normalizeCourseHierarchy(cur.templateSteps || []);
      const topic = findTopicInHierarchy(hier, state.courseTopicId);
      if (!topic || !topic.steps[idx]) return;
      state.stepAddMenuOpen = false;
      if (state.courseStepIdx !== idx) {
        delete state.previewAttempts.__live__;
        syncStepEditorForTopicStep(topic, idx);
        state.stepKindMenuIdx = idx;
      } else {
        state.stepKindMenuIdx = state.stepKindMenuIdx === idx ? -1 : idx;
      }
      renderApp();
    };
    ACTIONS["ta-step-kind-pick"] = (el) => {
      const nextKind = (el && el.dataset && el.dataset.kind) || "theory";
      const nextQtype = (el && el.dataset && el.dataset.qtype) || "";
      state.newStep.kind = ["theory", "practice", "test", "code", "homework"].includes(nextKind) ? nextKind : "theory";
      if (nextQtype && QUIZ_FORMATS.some((f) => f.id === nextQtype)) {
        state.newStep.qtype = nextQtype === "single"
          ? ((Array.isArray(state.newStep.correctIndices) && state.newStep.correctIndices.length > 1) ? "multi" : "single")
          : nextQtype;
      }
      state.newStep.badge = "";
      state.stepKindMenuIdx = -1;
      state.mdPopover = "";
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-quiz-fmt"] = (el) => {
      const qt = (el && el.dataset && el.dataset.qtype) || "single";
      if (QUIZ_FORMATS.some((f) => f.id === qt)) {
        if (state.newStep.kind !== "test" && state.newStep.kind !== "practice") {
          state.newStep.kind = "practice";
        }
        state.newStep.qtype = qt === "single"
          ? ((Array.isArray(state.newStep.correctIndices) && state.newStep.correctIndices.length > 1) ? "multi" : "single")
          : qt;
        state.newStep.badge = "";
        delete state.previewAttempts.__live__;
        TA.scheduleStepAutoSave(true);
        renderApp();
      }
    };
    ACTIONS["ta-ns-module-pick"] = (el) => {
      state.newStep.module = (el && el.dataset && el.dataset.mod) || "";
      renderApp();
    };
    ACTIONS["ta-ns-deliv-pick"] = (el) => {
      const picked = (el && el.dataset && el.dataset.val) || "";
      state.newStep.deliverableFormat = toggleDeliverableFormat(state.newStep.deliverableFormat, picked);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-hw-check-toggle"] = () => {
      if (!state.newStep || typeof state.newStep !== "object") return;
      state.newStep.checkMode = state.newStep.checkMode === "auto" ? "manual" : "auto";
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-hw-file-del"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.idx);
      if (!state.newStep || !Array.isArray(state.newStep.hwFiles)) return;
      if (!Number.isInteger(idx) || idx < 0 || idx >= state.newStep.hwFiles.length) return;
      state.newStep.hwFiles.splice(idx, 1);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-ns-deadline-clear"] = () => {
      state.newStep.deadline = "";
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-lang-pick"] = (el) => {
      const lg = (el && el.dataset && el.dataset.lang) || "python";
      if (CODE_LANGS.some((l) => l.id === lg)) state.newStep.lang = lg;
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-code-insert-tpl"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "starter";
      const langObj = getCodeLangObj(state.newStep.lang);
      const tpl = CODE_LANG_TEMPLATES[langObj.id] || CODE_LANG_TEMPLATES.other;
      if (target === "solution") state.newStep.solutionCode = tpl.starter;
      else state.newStep.starterCode = tpl.starter;
      const allEmpty = !Array.isArray(state.newStep.tests) || state.newStep.tests.every((t) => !t || (!String(t.stdin || "").trim() && !String(t.expected || "").trim()));
      if (allEmpty && (tpl.sampleIn || tpl.sampleOut)) {
        state.newStep.tests = [{ stdin: tpl.sampleIn, expected: tpl.sampleOut, hidden: false }];
      }
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-code-copy-starter"] = () => {
      const starter = String(state.newStep.starterCode || "");
      if (!starter.trim()) {
        notify("Стартовый шаблон пока пустой");
        return;
      }
      state.newStep.solutionEnabled = true;
      state.newStep.solutionCode = starter;
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-code-copy"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "starter";
      const txt = target === "solution" ? String(state.newStep.solutionCode || "") : String(state.newStep.starterCode || "");
      if (!txt.trim()) {
        notify("Поле кода пустое");
        return;
      }
      try {
        if (typeof navigator !== "undefined" && navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(txt);
        }
      } catch (e) { /* игнор */ }
      notify("Код скопирован ✓");
    };
    ACTIONS["ta-code-clear"] = (el) => {
      const target = (el && el.dataset && el.dataset.target) || "starter";
      if (target === "solution") state.newStep.solutionCode = "";
      else state.newStep.starterCode = "";
      state.codeEditorRun = null;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-code-run-editor"] = (el) => {
      TA.runEditorCodeTests((el && el.dataset && el.dataset.source) || "auto");
    };
    ACTIONS["ta-code-run-clear"] = () => {
      state.codeEditorRun = null;
      renderApp();
    };
    ACTIONS["ta-step-pair-add"] = () => {
      if (!Array.isArray(state.newStep.pairs)) state.newStep.pairs = [];
      if (state.newStep.pairs.length < 10) state.newStep.pairs.push({ l: "", r: "" });
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-pair-del"] = (el) => {
      const pi = Number(el && el.dataset && el.dataset.pairIdx);
      if (!Number.isInteger(pi) || !Array.isArray(state.newStep.pairs) || state.newStep.pairs.length <= 2) return;
      state.newStep.pairs.splice(pi, 1);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-order-add"] = () => {
      if (!Array.isArray(state.newStep.orderItems)) state.newStep.orderItems = [];
      if (state.newStep.orderItems.length < 10) state.newStep.orderItems.push("");
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-order-del"] = (el) => {
      const oi = Number(el && el.dataset && el.dataset.orderIdx);
      if (!Number.isInteger(oi) || !Array.isArray(state.newStep.orderItems) || state.newStep.orderItems.length <= 2) return;
      state.newStep.orderItems.splice(oi, 1);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-classify-cat"] = (el) => {
      const ri = Number(el && el.dataset && el.dataset.clsIdx);
      const ci = Number(el && el.dataset && el.dataset.catIdx);
      if (Number.isInteger(ri) && (ci === 0 || ci === 1) && state.newStep.classifyRows[ri]) {
        state.newStep.classifyRows[ri].answer = ci;
        TA.scheduleStepAutoSave(true);
        renderApp();
      }
    };
    ACTIONS["ta-step-classify-add"] = () => {
      if (!Array.isArray(state.newStep.classifyRows)) state.newStep.classifyRows = [];
      if (state.newStep.classifyRows.length < 12) state.newStep.classifyRows.push({ text: "", answer: 0 });
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-classify-del"] = (el) => {
      const ri = Number(el && el.dataset && el.dataset.clsIdx);
      if (!Number.isInteger(ri) || !Array.isArray(state.newStep.classifyRows) || state.newStep.classifyRows.length <= 1) return;
      state.newStep.classifyRows.splice(ri, 1);
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-test-add"] = () => {
      if (!Array.isArray(state.newStep.tests)) state.newStep.tests = [];
      if (state.newStep.tests.length < 12) state.newStep.tests.push({ stdin: "", expected: "", hidden: false });
      state.codeEditorRun = null;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-test-dup"] = (el) => {
      const ti = Number(el && el.dataset && el.dataset.testIdx);
      if (!Array.isArray(state.newStep.tests)) state.newStep.tests = [];
      if (!Number.isInteger(ti) || !state.newStep.tests[ti] || state.newStep.tests.length >= 12) return;
      const src = state.newStep.tests[ti];
      state.newStep.tests.splice(ti + 1, 0, {
        stdin: String(src.stdin || ""),
        expected: String(src.expected || ""),
        hidden: !!src.hidden
      });
      state.codeEditorRun = null;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-test-del"] = (el) => {
      const ti = Number(el && el.dataset && el.dataset.testIdx);
      if (!Number.isInteger(ti) || !Array.isArray(state.newStep.tests) || state.newStep.tests.length <= 1) return;
      state.newStep.tests.splice(ti, 1);
      state.codeEditorRun = null;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-test-hidden"] = (el) => {
      const ti = Number(el && el.dataset && el.dataset.testIdx);
      if (Number.isInteger(ti) && state.newStep.tests[ti]) {
        state.newStep.tests[ti].hidden = !state.newStep.tests[ti].hidden;
        TA.scheduleStepAutoSave(true);
        renderApp();
      }
    };
    ACTIONS["ta-prev-code-run"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      if (pk) TA.runPreviewCodeTests(pk);
    };
    ACTIONS["ta-prev-code-submit"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const step = pk ? findStepByPreviewKey(pk) : null;
      const att = pk ? state.previewAttempts[pk] : null;
      if (!step || !att || !String(att.code || "").trim()) return;
      att.checked = true;
      att.ok = true;
      att.submitted = true;
      markPreviewKeyDone(pk, "solved");
      renderApp();
    };
    ACTIONS["ta-prev-hw-done"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      if (!pk) return;
      const step = findStepByPreviewKey(pk);
      const isAuto = Boolean(step && step.checkMode === "auto");
      markPreviewKeyDone(pk, "solved");
      notify(isAuto
        ? "Задание проверено автоматически (предпросмотр) ✓"
        : "Задание отправлено в «Проверка» (предпросмотр) ✓");
      renderApp();
    };
    ACTIONS["ta-prev-hw-file-pick"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      if (!pk || typeof document === "undefined" || typeof document.getElementById !== "function") return;
      const inp = document.getElementById(`cb-prev-hw-file-${pk}`);
      if (inp && typeof inp.click === "function") inp.click();
    };
    ACTIONS["ta-prev-hw-file-del"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const idx = Number(el && el.dataset && el.dataset.idx);
      const att = pk ? state.previewAttempts[pk] : null;
      if (!att || !Array.isArray(att.files) || !Number.isInteger(idx) || idx < 0 || idx >= att.files.length) return;
      att.files.splice(idx, 1);
      renderApp();
    };
    ACTIONS["ta-prev-code-reset"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const step = pk ? findStepByPreviewKey(pk) : null;
      if (!step) return;
      state.previewAttempts[pk] = initPreviewAttempt(step);
      renderApp();
    };
    ACTIONS["ta-prev-code-fill-sol"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const step = pk ? findStepByPreviewKey(pk) : null;
      if (!step || !step.solutionCode) return;
      const att = state.previewAttempts[pk] || initPreviewAttempt(step);
      att.code = String(step.solutionCode || "");
      att.dirty = true;
      att.checked = false;
      att.ok = false;
      att.results = null;
      att.runError = "";
      state.previewAttempts[pk] = att;
      renderApp();
    };
    ACTIONS["ta-step-edit"] = (el) => {
      const cid = el.dataset.course || state.courseOpenId || state.activeCourseId;
      const idx = Number(el.dataset.idx);
      const course = (state.data.courses || []).find((c) => c.id === cid);
      if (!course || !Number.isInteger(idx) || !course.templateSteps || !course.templateSteps[idx]) return;
      loadStepIntoEditor(course.templateSteps[idx], idx);
      renderApp();
    };
    ACTIONS["ta-prev-pick"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const idx = Number(el && el.dataset && el.dataset.idx);
      if (!pk || !Number.isInteger(idx)) return;
      const att = state.previewAttempts[pk] || (state.previewAttempts[pk] = {});
      if (att.checked) return;
      if (Array.isArray(att.picks)) {
        const s = new Set(att.picks);
        if (s.has(idx)) s.delete(idx);
        else s.add(idx);
        att.picks = Array.from(s);
      } else {
        att.pick = idx;
      }
      renderApp();
    };
    ACTIONS["ta-prev-match"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const row = Number(el && el.dataset && el.dataset.row);
      const val = Number(el && el.dataset && el.dataset.val);
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !Number.isInteger(row) || !Number.isInteger(val)) return;
      if (!Array.isArray(att.pairs)) att.pairs = [];
      att.pairs[row] = val;
      renderApp();
    };
    ACTIONS["ta-prev-order"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const idx = Number(el && el.dataset && el.dataset.idx);
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !Number.isInteger(idx)) return;
      if (!Array.isArray(att.order)) att.order = [];
      const pos = att.order.indexOf(idx);
      if (pos >= 0) att.order.splice(pos, 1);
      else att.order.push(idx);
      renderApp();
    };
    ACTIONS["ta-prev-order-clear"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const att = state.previewAttempts[pk];
      if (att && !att.checked) { att.order = []; renderApp(); }
    };
    ACTIONS["ta-prev-gap-slot"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const sIdx = Number(el && el.dataset && el.dataset.slot);
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !Array.isArray(att.gaps) || !Number.isInteger(sIdx) || sIdx < 0 || sIdx >= att.gaps.length) return;
      if (att.gaps[sIdx]) att.gaps[sIdx] = "";
      att.activeSlot = sIdx;
      renderApp();
    };
    ACTIONS["ta-prev-gap-chip"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const val = String((el && el.dataset && el.dataset.val) || "");
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !val || !Array.isArray(att.gaps) || !att.gaps.length) return;
      const firstEmpty = () => {
        const i = att.gaps.findIndex((g) => !g);
        return i >= 0 ? i : 0;
      };
      const target = Number.isInteger(att.activeSlot) && att.activeSlot >= 0 && att.activeSlot < att.gaps.length
        ? att.activeSlot
        : firstEmpty();
      att.gaps[target] = val;
      att.activeSlot = firstEmpty();
      renderApp();
    };
    ACTIONS["ta-prev-punct"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const num = Number(el && el.dataset && el.dataset.num);
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !Number.isInteger(num)) return;
      if (!Array.isArray(att.digits)) att.digits = [];
      const pos = att.digits.indexOf(num);
      if (pos >= 0) att.digits.splice(pos, 1);
      else att.digits.push(num);
      att.digits.sort((a, b) => a - b);
      renderApp();
    };
    ACTIONS["ta-prev-classify"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const row = Number(el && el.dataset && el.dataset.row);
      const val = Number(el && el.dataset && el.dataset.val);
      const att = state.previewAttempts[pk];
      if (!att || att.checked || !Number.isInteger(row) || (val !== 0 && val !== 1)) return;
      if (!Array.isArray(att.cats)) att.cats = [];
      att.cats[row] = val;
      renderApp();
    };
    ACTIONS["ta-prev-check"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const step = pk ? findStepByPreviewKey(pk) : null;
      const att = state.previewAttempts[pk];
      if (!step || !att) return;
      att.ok = evaluatePreviewStep(step, att);
      att.checked = true;
      if (att.ok) {
        markPreviewKeyDone(pk, "solved");
      }
      renderApp();
    };
    ACTIONS["ta-prev-reset"] = (el) => {
      const pk = (el && el.dataset && el.dataset.pkey) || "";
      const step = pk ? findStepByPreviewKey(pk) : null;
      if (step) {
        state.previewAttempts[pk] = initPreviewAttempt(step);
        renderApp();
      }
    };
    ACTIONS["ta-step-opt-toggle"] = (el) => {
      const oi = Number(el && el.dataset && el.dataset.optIdx);
      if (!Number.isInteger(oi)) return;
      const cur = new Set(Array.isArray(state.newStep.correctIndices) ? state.newStep.correctIndices : [0]);
      if (cur.has(oi)) {
        if (cur.size > 1) cur.delete(oi);
      } else {
        cur.add(oi);
      }
      if (!cur.size) cur.add(oi);
      state.newStep.correctIndices = Array.from(cur).sort((a, b) => a - b);
      if (state.newStep.qtype === "single" || state.newStep.qtype === "multi") {
        state.newStep.qtype = state.newStep.correctIndices.length > 1 ? "multi" : "single";
      }
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-opt-add"] = () => {
      if (!Array.isArray(state.newStep.options)) state.newStep.options = ["", ""];
      if (state.newStep.options.length < 8) state.newStep.options.push("");
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-opt-del"] = (el) => {
      const oi = Number(el && el.dataset && el.dataset.optIdx);
      if (!Number.isInteger(oi) || !Array.isArray(state.newStep.options) || state.newStep.options.length <= 2) return;
      state.newStep.options.splice(oi, 1);
      state.newStep.correctIndices = (state.newStep.correctIndices || [0])
        .filter((n) => n !== oi)
        .map((n) => (n > oi ? n - 1 : n));
      if (!state.newStep.correctIndices.length) state.newStep.correctIndices = [0];
      if (state.newStep.qtype === "single" || state.newStep.qtype === "multi") {
        state.newStep.qtype = state.newStep.correctIndices.length > 1 ? "multi" : "single";
      }
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-gap-insert"] = () => {
      const area = typeof document !== "undefined" && typeof document.getElementById === "function"
        ? document.getElementById("cb-ns-gaps-text")
        : null;
      const cur = String(state.newStep.gapsText || "");
      let nextVal = cur;
      if (area && typeof area.selectionStart === "number" && typeof area.selectionEnd === "number") {
        const s = area.selectionStart;
        const e = area.selectionEnd;
        const sel = cur.slice(s, e);
        const inside = sel.trim() ? sel : "ответ";
        nextVal = `${cur.slice(0, s)}[${inside}]${cur.slice(e)}`;
      } else {
        nextVal = cur ? `${cur} [ответ]` : "[ответ]";
      }
      state.newStep.gapsText = nextVal;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-punct-insert"] = () => {
      const area = typeof document !== "undefined" && typeof document.getElementById === "function"
        ? document.getElementById("cb-ns-punct-text")
        : null;
      const cur = String(state.newStep.punctText || "");
      const parsed = parsePunctTemplate(cur, state.newStep.punctAnswer);
      const nextNum = (parsed.digits.length ? parsed.digits[parsed.digits.length - 1] : 0) + 1;
      const token = `(${nextNum})`;
      let nextVal = cur;
      if (area && typeof area.selectionStart === "number" && typeof area.selectionEnd === "number") {
        const s = area.selectionStart;
        const e = area.selectionEnd;
        const before = cur.slice(0, s);
        const after = cur.slice(e);
        const needPre = before && !/\s$/.test(before) ? " " : "";
        const needPost = after && !/^\s/.test(after) ? " " : "";
        nextVal = `${before}${needPre}${token}${needPost}${after}`;
      } else {
        nextVal = cur ? `${cur} ${token}` : token;
      }
      state.newStep.punctText = nextVal;
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-punct-toggle"] = (el) => {
      const num = Number(el && el.dataset && el.dataset.num);
      if (!Number.isInteger(num) || num <= 0) return;
      const cur = new Set((Array.isArray(state.newStep.punctAnswer) ? state.newStep.punctAnswer : []).map(Number));
      if (cur.has(num)) cur.delete(num);
      else cur.add(num);
      state.newStep.punctAnswer = Array.from(cur).filter((n) => Number.isInteger(n) && n > 0).sort((a, b) => a - b);
      delete state.previewAttempts.__live__;
      TA.scheduleStepAutoSave(true);
      renderApp();
    };
    ACTIONS["ta-step-preview"] = (el) => {
      const idx = Number(el.dataset.idx);
      state.previewStepIdx = state.previewStepIdx === idx ? -1 : idx;
      renderApp();
    };
    ACTIONS["ta-step-move"] = async (el) => {
      const cid = el.dataset.course;
      const idx = Number(el.dataset.idx);
      const dir = Number(el.dataset.dir);
      const course = (state.data.courses || []).find((c) => c.id === cid);
      if (!course || !Number.isInteger(idx)) return;
      const steps = listMoveStep(course.templateSteps || [], idx, dir);
      if (!steps) return;
      await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}/steps`, { method: "PUT", body: JSON.stringify({ steps }) }).catch((e) => notify(e.message));
      await refreshState();
    };
    ACTIONS["ta-step-form-toggle"] = () => {
      state.stepFormOpen = !state.stepFormOpen;
      if (!state.stepFormOpen) {
        state.editingStepIdx = -1;
        state.newStep = defaultNewStep();
      }
      renderApp();
    };
    ACTIONS["ta-mat-form-toggle"] = () => {
      if (state.matFormOpen && state.newMat && state.newMat.uploading && typeof TA.cancelMaterialUpload === "function") {
        TA.cancelMaterialUpload();
      }
      state.matFormOpen = !state.matFormOpen;
      renderApp();
    };
    ACTIONS["ta-mat-upload-pause"] = () => {
      if (typeof TA.toggleMaterialUploadPause === "function") TA.toggleMaterialUploadPause();
    };
    ACTIONS["ta-mat-upload-cancel"] = () => {
      if (typeof TA.cancelMaterialUpload === "function") TA.cancelMaterialUpload();
    };
    ACTIONS["ta-mat-file-remove"] = (el) => {
      const idx = Number(el && el.dataset && el.dataset.idx);
      if (!Number.isInteger(idx) || !state.newMat || !Array.isArray(state.newMat.files)) return;
      state.newMat.files.splice(idx, 1);
      renderApp();
    };
    ACTIONS["ta-step-delete"] = async (el) => {
      const cid = el.dataset.course;
      const idx = Number(el.dataset.idx);
      const course = (state.data.courses || []).find((c) => c.id === cid);
      if (!course) return;
      const next = (course.templateSteps || []).filter((_, i) => i !== idx);
      await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}/steps`, { method: "PUT", body: JSON.stringify({ steps: next }) }).catch(() => null);
      await refreshState();
    };
  }

  function registerCourseBuilderForms(FORMS) {
    FORMS["ta-course-form"] = () => submitCreateCourse();
    FORMS["ta-course-edit-form"] = async (form) => {
      const cid = form && form.dataset ? form.dataset.id : (state.courseOpenId || state.activeCourseId);
      const title = String(state.editCourse.title || "").trim();
      if (!title) { notify("Укажите название курса"); return; }
      const groups = Array.isArray(state.editCourse.groups)
        ? state.editCourse.groups
        : String(state.editCourse.groups || "").split(",").map((x) => x.trim()).filter(Boolean);
      try {
        setCourseTone(cid, state.editCourse.tone || "blue");
        await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}`, {
          method: "PATCH",
          body: JSON.stringify({
            title,
            subject: String(state.editCourse.subject || "").trim(),
            categoryPath: String(state.editCourse.categoryPath || "").trim(),
            description: String(state.editCourse.description || "").trim(),
            isPublished: !!state.editCourse.isPublished,
            groups
          })
        });
        state.editCourseOpen = false;
        state.editCourse._courseId = "";
        await refreshState();
        notify("Настройки курса сохранены ✓");
      } catch (e) { notify(e.message); }
    };
    FORMS["ta-step-form"] = async () => {
      const course = getActiveStudioCourse();
      if (!course) return;
      delete state.previewAttempts.__live__;
      if (state.editingStepIdx >= 0 && state.courseTopicId) {
        TA.updateStepSaveStatusUI("saving");
        TA.syncEditorStepToCourseMemory();
        await TA.flushStepAutoSave({ syncNow: true, withToast: true });
        return;
      }
      const nextStep = buildStepPayloadFromEditor();
      const prevSteps = (course.templateSteps || []).slice();
      const savedIdx = prevSteps.length;
      prevSteps.push(nextStep);
      loadStepIntoEditor(nextStep, savedIdx, { openLegacyForm: false });
      await commitCourseSteps(course, prevSteps, "Шаг сохранён ✓");
    };
    FORMS["ta-mat-form"] = async (form) => {
      const cid = form && form.dataset ? form.dataset.id : state.activeCourseId;
      const nm = state.newMat || {};
      if (nm.uploading) {
        notify("Дождитесь окончания загрузки файла");
        return;
      }
      const files = Array.isArray(nm.files) ? nm.files : [];
      const title = String(nm.title || "").trim() || (files[0] ? String(files[0].name || "").replace(/\.[^.]+$/, "") : "");
      if (!title) {
        notify("Укажите название или прикрепите файл");
        return;
      }
      const fileLines = files.map((f) => {
        const cleanName = String(f.name || "Файл").replace(/[\[\]|]/g, " ").trim() || "Файл";
        return f.sizeLabel ? `[file:${cleanName}|${f.sizeLabel}](${f.url})` : `[file:${cleanName}](${f.url})`;
      });
      const textPart = String(nm.contentMd || "").trim();
      const contentMd = [textPart, ...fileLines].filter(Boolean).join("\n\n");
      await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cid)}/materials`, {
        method: "POST",
        body: JSON.stringify({
          docTitle: String(nm.docTitle || "").trim() || "Материалы курса",
          section: "",
          title,
          deliverableFormat: "",
          contentMd
        })
      }).catch((e) => notify(e.message));
      state.newMat = typeof TA.defaultNewMat === "function"
        ? TA.defaultNewMat()
        : { docTitle: "Материалы курса", section: "", title: "", contentMd: "", deliverableFormat: "", files: [], uploading: false, uploadPct: 0, uploadName: "" };
      state.matFormOpen = false;
      await refreshState();
      notify("Материал добавлен ✓");
    };
  }

  function attachUploadedItemsToTopic(topicId, items) {
    const tid = String(topicId || "").trim();
    const list = Array.isArray(items) ? items.filter((it) => it && it.url) : [];
    if (!tid || !list.length) return false;
    const cur = getActiveStudioCourse();
    if (!cur) return false;
    TA.flushPendingStepAutoSave();
    const steps = (cur.templateSteps || []).slice();
    const hier = normalizeCourseHierarchy(steps);
    const topic = findTopicInHierarchy(hier, tid);
    if (!topic) return false;

    const mdLines = list.map((it) => {
      if (it.isImage) {
        const cleanAlt = String(it.name || "Фото").replace(/[\[\]|]/g, " ").trim() || "Фото";
        return `![${cleanAlt}](${it.url})`;
      }
      const cleanName = String(it.name || "Файл").replace(/[\[\]|]/g, " ").trim() || "Файл";
      const cleanSize = String(it.sizeLabel || "").replace(/[\[\]|]/g, " ").trim();
      return `[file:${cleanSize ? `${cleanName}|${cleanSize}` : cleanName}](${it.url})`;
    });
    const snippet = mdLines.join("\n");

    const topicSteps = Array.isArray(topic.steps) ? topic.steps : [];
    const targetRef = topicSteps.find((r) => r && r.step && stepLogicalKind(r.step) === "theory") || topicSteps[0] || null;
    if (targetRef && targetRef.step) {
      const prevStep = JSON.parse(JSON.stringify(targetRef.step));
      const blocks = Array.isArray(prevStep.blocks) ? prevStep.blocks.slice() : [];
      const firstPIdx = blocks.findIndex((b) => b && b.type === "p");
      const baseMd = String(prevStep.contentMd || (firstPIdx >= 0 ? blocks[firstPIdx].text : "") || "").replace(/\s+$/g, "");
      const nextMd = baseMd ? `${baseMd}\n${snippet}` : snippet;
      prevStep.contentMd = nextMd;
      if (firstPIdx >= 0) {
        blocks[firstPIdx] = Object.assign({}, blocks[firstPIdx], { text: nextMd });
      } else {
        blocks.unshift({ type: "p", text: nextMd });
      }
      prevStep.blocks = blocks;
      steps[targetRef.flatIdx] = prevStep;
      if (state.courseTopicId === tid && state.editingStepIdx === targetRef.flatIdx) {
        state.newStep.body = nextMd;
      }
    } else {
      const newStep = {
        id: "step-" + Date.now(),
        moduleId: topic.moduleId,
        module: topic.moduleTitle || "",
        moduleSubtitle: topic.moduleSubtitle || undefined,
        topicId: topic.id,
        topicCode: topic.code || undefined,
        topicTitle: topic.title || "",
        kind: "theory",
        badge: "Теория · Блок 1",
        title: topic.title ? `Материалы: ${topic.title}` : "Материалы темы",
        blocks: [{ type: "p", text: snippet }],
        contentMd: snippet
      };
      if (topic.moduleHidden) newStep.moduleHidden = true;
      if (topic.hidden) newStep.topicHidden = true;
      steps.push(newStep);
    }

    const msg = list.length === 1
      ? `Файл прикреплён к теме «${topic.title || "Без названия"}» ✓`
      : `Прикреплено файлов (${list.length}) к теме «${topic.title || "Без названия"}» ✓`;
    commitCourseSteps(cur, steps, msg);
    return true;
  }

  function triggerPptxDownload(pres) {
    if (!pres || typeof document === "undefined" || typeof document.createElement !== "function") return;
    let href = "";
    let revokeUrl = "";
    if (pres.dataBase64 && typeof atob === "function" && typeof Blob !== "undefined" && typeof URL !== "undefined" && typeof URL.createObjectURL === "function") {
      try {
        const bin = atob(String(pres.dataBase64));
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
        const blob = new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.presentationml.presentation" });
        href = URL.createObjectURL(blob);
        revokeUrl = href;
      } catch (e) { /* игнор */ }
    } else if (pres.downloadUrl) {
      const sq = typeof scopeQuery === "function" ? scopeQuery() : "";
      href = String(pres.downloadUrl) + (String(pres.downloadUrl).includes("?") ? "" : sq);
    }
    if (!href) return;
    const link = document.createElement("a");
    if (!link) return;
    link.href = href;
    link.download = pres.filename || "presentation.pptx";
    if (link.style) link.style.display = "none";
    if (document.body && typeof document.body.appendChild === "function") {
      document.body.appendChild(link);
    }
    if (typeof link.click === "function") link.click();
    if (link.parentNode && typeof link.parentNode.removeChild === "function") {
      link.parentNode.removeChild(link);
    }
    if (revokeUrl && typeof setTimeout === "function") {
      setTimeout(() => {
        try { URL.revokeObjectURL(revokeUrl); } catch (e) { /* игнор */ }
      }, 2000);
    }
  }

  async function exportCourseScopePptx(scopeType, targetId) {
    const busyKey = `${scopeType}:${targetId}`;
    if (state.pptxExportBusyKey) return null;
    if (typeof TA.flushPendingStepAutoSave === "function") {
      await TA.flushPendingStepAutoSave();
    } else if (typeof TA.syncEditorStepToCourseMemory === "function") {
      TA.syncEditorStepToCourseMemory();
    }
    const cur = getActiveStudioCourse();
    if (!cur) return null;
    const hier = normalizeCourseHierarchy(cur.templateSteps || []);

    let payload = null;
    if (scopeType === "topic") {
      const topic = findTopicInHierarchy(hier, targetId);
      if (!topic) return null;
      const mod = hier.modules.find((m) => m.id === topic.moduleId) || { number: topic.moduleNumber || 1, title: topic.moduleTitle || "", subtitle: "" };
      payload = {
        scopeType: "topic",
        moduleId: mod.id || topic.moduleId || "",
        topicId: topic.id,
        moduleNumber: mod.number || 1,
        moduleTitle: mod.title || "",
        moduleSubtitle: mod.subtitle || "",
        topicTitle: topic.title || "Тема",
        courseTitle: cur.title || "Учебный курс",
        courseSubject: cur.subject || "",
        courseTone: cur.tone || "blue",
        topics: [{ id: topic.id, title: topic.title || "", steps: topic.steps.map((r) => r.step) }]
      };
    } else {
      const mod = hier.modules.find((m) => m.id === targetId);
      if (!mod) return null;
      payload = {
        scopeType: "module",
        moduleId: mod.id,
        topicId: "",
        moduleNumber: mod.number || 1,
        moduleTitle: mod.title || "",
        moduleSubtitle: mod.subtitle || "",
        topicTitle: "",
        courseTitle: cur.title || "Учебный курс",
        courseSubject: cur.subject || "",
        courseTone: cur.tone || "blue",
        topics: mod.topics.map((t) => ({ id: t.id, title: t.title || "", steps: t.steps.map((r) => r.step) }))
      };
    }

    state.pptxExportBusyKey = busyKey;
    renderApp();
    try {
      const res = await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cur.id || "__draft__")}/export-pptx`, {
        method: "POST",
        body: JSON.stringify(payload)
      });
      if (res && res.presentation) {
        triggerPptxDownload(res.presentation);
        if (!cur.isDraft && Array.isArray(state.data.presentations)) {
          state.data.presentations.unshift(Object.assign({}, res.presentation, {
            id: res.presentation.presentationId,
            courseId: cur.id,
            groupName: (cur.groups || []).join(", ") || "Общий поток",
            topic: res.presentation.title || payload.topicTitle || payload.moduleTitle || cur.title
          }));
        }
        notify(`Презентация «${res.presentation.title || "PPTX"}» готова (${res.presentation.slideCount} сл.) ✓`);
        return res.presentation;
      }
      return null;
    } catch (e) {
      notify((e && e.message) || "Не удалось сформировать презентацию.");
      return null;
    } finally {
      state.pptxExportBusyKey = "";
      renderApp();
    }
  }

  function triggerPdfDownload(doc) {
    if (!doc || typeof document === "undefined" || typeof document.createElement !== "function") return;
    if (!doc.dataBase64 || typeof atob !== "function" || typeof Blob === "undefined" || typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
      return;
    }
    try {
      const bin = atob(String(doc.dataBase64));
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const blob = new Blob([bytes], { type: "application/pdf" });
      const href = URL.createObjectURL(blob);
      const link = document.createElement("a");
      if (!link) return;
      link.href = href;
      link.download = doc.filename || "notes.pdf";
      if (link.style) link.style.display = "none";
      if (document.body && typeof document.body.appendChild === "function") {
        document.body.appendChild(link);
      }
      if (typeof link.click === "function") link.click();
      if (link.parentNode && typeof link.parentNode.removeChild === "function") {
        link.parentNode.removeChild(link);
      }
      if (typeof setTimeout === "function") {
        setTimeout(() => {
          try { URL.revokeObjectURL(href); } catch (e) { /* игнор */ }
        }, 2000);
      }
    } catch (e) { /* игнор */ }
  }

  async function exportCourseScopePdf(scopeType, targetId, opts) {
    const busyKey = `${scopeType}:${targetId}`;
    if (state.pdfExportBusyKey) return null;
    if (typeof TA.flushPendingStepAutoSave === "function") {
      await TA.flushPendingStepAutoSave();
    } else if (typeof TA.syncEditorStepToCourseMemory === "function") {
      TA.syncEditorStepToCourseMemory();
    }
    const cur = getActiveStudioCourse();
    if (!cur) return null;
    const hier = normalizeCourseHierarchy(cur.templateSteps || []);

    let payload = null;
    if (scopeType === "topic") {
      const topic = findTopicInHierarchy(hier, targetId);
      if (!topic) return null;
      const mod = hier.modules.find((m) => m.id === topic.moduleId) || { number: topic.moduleNumber || 1, title: topic.moduleTitle || "", subtitle: "" };
      payload = {
        scopeType: "topic",
        moduleId: mod.id || topic.moduleId || "",
        topicId: topic.id,
        moduleNumber: mod.number || 1,
        moduleTitle: mod.title || "",
        moduleSubtitle: mod.subtitle || "",
        topicTitle: topic.title || "Тема",
        courseTitle: cur.title || "Учебный курс",
        courseSubject: cur.subject || "",
        courseTone: cur.tone || "blue",
        includeAnswers: Boolean(opts && opts.includeAnswers),
        topics: [{ id: topic.id, title: topic.title || "", steps: topic.steps.map((r) => r.step) }]
      };
    } else {
      const mod = hier.modules.find((m) => m.id === targetId);
      if (!mod) return null;
      payload = {
        scopeType: "module",
        moduleId: mod.id,
        topicId: "",
        moduleNumber: mod.number || 1,
        moduleTitle: mod.title || "",
        moduleSubtitle: mod.subtitle || "",
        topicTitle: "",
        courseTitle: cur.title || "Учебный курс",
        courseSubject: cur.subject || "",
        courseTone: cur.tone || "blue",
        includeAnswers: Boolean(opts && opts.includeAnswers),
        topics: mod.topics.map((t) => ({ id: t.id, title: t.title || "", steps: t.steps.map((r) => r.step) }))
      };
    }

    state.pdfExportBusyKey = busyKey;
    renderApp();
    try {
      const res = await apiCall(`/api/teacher-agent/courses/${encodeURIComponent(cur.id || "__draft__")}/export-pdf`, {
        method: "POST",
        body: JSON.stringify(payload)
      });
      if (res && res.document) {
        triggerPdfDownload(res.document);
        const msTxt = res.document.compileMs != null ? ` (${res.document.compileMs} мс)` : "";
        notify(`PDF-конспект «${res.document.title || "PDF"}» готов${msTxt} ✓`);
        return res.document;
      }
      return null;
    } catch (e) {
      notify((e && e.message) || "Не удалось собрать PDF-конспект.");
      return null;
    } finally {
      state.pdfExportBusyKey = "";
      renderApp();
    }
  }

  Object.assign(TA, {
    stepLogicalKind,
    stepKindRu,
    formatRichTextHTML,
    renderMarkdownBodyHTML,
    fitSdoCrumbsEl,
    buildPresetSteps,
    initPreviewAttempt,
    findStepByPreviewKey,
    markPreviewKeyDone,
    markPreviewStepDone,
    normalizeCourseHierarchy,
    filterVisibleHierarchy,
    findTopicInHierarchy,
    buildStepPayloadFromEditor,
    loadStepIntoEditor,
    isAnyDeliverableFormat,
    normalizeDeliverableToken,
    isDeliverableChipActive,
    toggleDeliverableFormat,
    normalizeDeadlineDateIso,
    formatDeadlineDateRu,
    getActiveStudioCourse,
    commitCourseSteps,
    reorderCourseTopic,
    attachUploadedItemsToTopic,
    exportCourseScopePptx,
    exportCourseScopePdf,
    renderCoursesTabHTML,
    viewCourseBuilder,
    handleCourseBuilderInput,
    filterGroupSuggestions,
    refreshGroupPickerDropdownDOM,
    registerCourseBuilderActions,
    registerCourseBuilderForms
  });
})();
