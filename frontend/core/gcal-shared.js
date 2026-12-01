/* Общие утилиты и HTML-рендереры Google-style календаря (ученик + преподаватель). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : (typeof window !== "undefined" ? window : {});
  const EGE = (root.EGE = root.EGE || {});
  const { esc } = EGE.utils || { esc: (s) => String(s == null ? "" : s) };
  const GCAL_ICON_FALLBACKS = {
    x: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    video: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="23 7 16 12 23 17 23 7"/><rect x="1" y="5" width="15" height="14" rx="2" ry="2"/></svg>',
    cal: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>'
  };
  function icon(name) {
    if (EGE.ui && typeof EGE.ui.icon === "function") {
      const svg = EGE.ui.icon(name);
      if (svg) return svg;
    }
    return GCAL_ICON_FALLBACKS[name] || "";
  }

  const GCAL_MONTHS_NOM = [
    "Январь", "Февраль", "Март", "Апрель", "Май", "Июнь",
    "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь"
  ];
  const GCAL_MINI_WD = ["П", "В", "С", "Ч", "П", "С", "В"];
  const GCAL_COLOR_CHOICES = [
    { id: "blue", label: "Синий" },
    { id: "amber", label: "Жёлтый" },
    { id: "green", label: "Зелёный" },
    { id: "purple", label: "Фиолетовый" },
    { id: "rose", label: "Красный" }
  ];

  function parseTimeToMinutes(raw, fallbackMin) {
    const m = String(raw || "").trim().match(/^(\d{1,2}):(\d{2})$/);
    if (!m) return fallbackMin;
    const hh = Number(m[1]);
    const mm = Number(m[2]);
    if (!Number.isFinite(hh) || !Number.isFinite(mm)) return fallbackMin;
    return Math.max(0, Math.min(1440, hh * 60 + mm));
  }

  function formatMinutesToHHMM(mins) {
    const clamped = Math.max(0, Math.min(24 * 60, Math.round(mins)));
    const hh = Math.floor(clamped / 60);
    const mm = clamped % 60;
    return `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`;
  }

  const MAX_END_MIN = 48 * 60;

  function snapToQuarter(mins) {
    return Math.max(0, Math.min(24 * 60, Math.round((Number(mins) || 0) / 15) * 15));
  }

  function snapToQuarterRange(mins, maxMin) {
    const cap = Number(maxMin) > 0 ? Number(maxMin) : MAX_END_MIN;
    return Math.max(0, Math.min(cap, Math.round((Number(mins) || 0) / 15) * 15));
  }

  function parseEndTimeToMinutes(raw, startMin, fallbackMin, explicitNextDay) {
    const str = String(raw || "").trim();
    const sMin = Number.isFinite(Number(startMin)) ? Number(startMin) : 0;
    const fb = Number.isFinite(Number(fallbackMin)) ? Number(fallbackMin) : Math.min(MAX_END_MIN, sMin + 60);
    const m = str.match(/^(\d{1,2}):(\d{2})(\+1)?$/);
    if (!m) return fb;
    const hh = Number(m[1]);
    const mm = Number(m[2]);
    if (!Number.isFinite(hh) || !Number.isFinite(mm)) return fb;
    const base = Math.max(0, Math.min(1440, hh * 60 + mm));
    if (m[3] || explicitNextDay) {
      return Math.max(1440, Math.min(MAX_END_MIN, 1440 + base));
    }
    return base;
  }

  function formatEndValue(endMin) {
    const clamped = Math.max(0, Math.min(MAX_END_MIN, Math.round(Number(endMin) || 0)));
    if (clamped <= 1440) return formatMinutesToHHMM(clamped);
    return `${formatMinutesToHHMM(clamped - 1440)}+1`;
  }

  function formatEndLabel(endMin) {
    const clamped = Math.max(0, Math.min(MAX_END_MIN, Math.round(Number(endMin) || 0)));
    if (clamped <= 1440) return formatMinutesToHHMM(clamped);
    return `${formatMinutesToHHMM(clamped - 1440)} (+1 д.)`;
  }

  function formatRangeLabel(startMin, endMin) {
    const s = Math.max(0, Math.min(1440, Math.round(Number(startMin) || 0)));
    const e = Math.max(s + 15, Math.min(MAX_END_MIN, Math.round(Number(endMin) || s + 60)));
    return `${formatMinutesToHHMM(s)}–${formatEndLabel(e)}`;
  }

  const QUARTER_TIMES_START = Array.from({ length: 96 }, (_, i) => formatMinutesToHHMM(i * 15));
  const QUARTER_TIMES_END = Array.from({ length: 96 }, (_, i) => formatMinutesToHHMM((i + 1) * 15));
  const QUARTER_TIMES_END_NEXT = Array.from({ length: 96 }, (_, i) => {
    const hhmm = formatMinutesToHHMM((i + 1) * 15);
    return { value: `${hhmm}+1`, label: `${hhmm} (+1 д.)` };
  });

  function capFirstStr(s) {
    const t = String(s || "").trim();
    return t ? t.charAt(0).toUpperCase() + t.slice(1) : "";
  }

  function parseUtcOffsetMin(tzStr) {
    const m = String(tzStr || "UTC+3").trim().match(/^UTC\s*([+-])(\d{1,2})(?::?(\d{2}))?$/i);
    if (!m) return 180;
    const sign = m[1] === "-" ? -1 : 1;
    const h = Number(m[2]) || 0;
    const mm = Number(m[3]) || 0;
    return sign * (h * 60 + mm);
  }

  function todayIsoInTz(tzStr) {
    const offsetMin = parseUtcOffsetMin(tzStr);
    const nowInTz = new Date(Date.now() + offsetMin * 60000);
    return `${nowInTz.getUTCFullYear()}-${String(nowInTz.getUTCMonth() + 1).padStart(2, "0")}-${String(nowInTz.getUTCDate()).padStart(2, "0")}`;
  }

  function shiftRangeByTz(startMin, endMin, sourceTz, targetTz) {
    const sRaw = Number(startMin) || 0;
    const dur = Math.max(15, Math.min(24 * 60, (Number(endMin) || 0) - sRaw));
    const diff = parseUtcOffsetMin(targetTz) - parseUtcOffsetMin(sourceTz);
    const shifted = sRaw + diff;
    const dayShift = Math.floor(shifted / 1440);
    const sMod = shifted - dayShift * 1440;
    const rawEnd = sMod + dur;
    const spansNext = rawEnd > 1440;
    const fullEndMin = Math.min(MAX_END_MIN, rawEnd);
    const overflowEndMin = spansNext ? Math.min(1440, fullEndMin - 1440) : 0;
    const eMod = Math.min(1440, fullEndMin);
    return {
      dayShift,
      startMin: sMod,
      endMin: eMod,
      fullStartMin: sMod,
      fullEndMin,
      spansNext,
      overflowEndMin,
      startTime: formatMinutesToHHMM(sMod),
      endTime: formatMinutesToHHMM(spansNext ? overflowEndMin : eMod),
      timeLabel: formatRangeLabel(sMod, fullEndMin)
    };
  }

  function buildNeighborDay(dayObj, deltaDays) {
    if (!dayObj) return null;
    const dow = ((Number(dayObj.dow) || 0) + deltaDays + 7) % 7;
    let iso = "";
    if (dayObj.iso) {
      const m = String(dayObj.iso).match(/^(\d{4})-(\d{2})-(\d{2})$/);
      if (m) {
        const dt = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + deltaDays));
        iso = `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, "0")}-${String(dt.getUTCDate()).padStart(2, "0")}`;
      }
    }
    return { dow, iso };
  }

  function calEventMatchesDay(ev, dayObj) {
    if (!ev || !dayObj) return false;
    if (ev.weekly) return String(ev.dow) === String(dayObj.dow);
    if (ev.dayIso && dayObj.iso) return String(ev.dayIso) === String(dayObj.iso);
    return String(ev.dow) === String(dayObj.dow);
  }

  function layoutOverlapEvents(events) {
    if (!Array.isArray(events) || !events.length) return [];
    const sorted = events.slice().sort((a, b) =>
      (a.startMin - b.startMin) ||
      ((a.isDone ? 0 : 1) - (b.isDone ? 0 : 1)) ||
      ((b.endMin - b.startMin) - (a.endMin - a.startMin))
    );
    let cluster = [];
    let clusterMaxEnd = -1;
    const buildBands = (subset) => {
      const bands = [];
      subset.forEach((ev) => {
        const last = bands[bands.length - 1];
        if (last && (ev.startMin - last.startMin) < 15) {
          last.items.push(ev);
          if (ev.endMin > last.endMin) last.endMin = ev.endMin;
        } else {
          bands.push({ startMin: ev.startMin, endMin: ev.endMin, items: [ev] });
        }
      });
      return bands;
    };
    const flushCluster = (items) => {
      if (!items.length) return;
      if (items.length === 1) {
        const only = items[0];
        only.leftPct = 0;
        only.widthPct = 100;
        only.zIndex = only.isDone ? 2 : 3;
        only.isOverlapFront = false;
        only.col = 0;
        only.cols = 1;
        return;
      }
      const doneItems = items.filter((ev) => Boolean(ev.isDone));
      const activeItems = items.filter((ev) => !ev.isDone);
      const groups = (doneItems.length && activeItems.length) ? [doneItems, activeItems] : [items];
      const placed = [];
      groups.forEach((grp) => {
        const isDoneGroup = Boolean(doneItems.length && activeItems.length && grp === doneItems);
        const bands = buildBands(grp);
        bands.forEach((band) => {
          const activeEarlier = placed.filter((p) => p.startMin < band.endMin && p.endMin > band.startMin);
          const depth = activeEarlier.length ? Math.max(...activeEarlier.map((p) => p._depth || 0)) + 1 : 0;
          const baseLeft = Math.min(35, depth * 7);
          const availW = Math.max(40, 100 - baseLeft);
          const slotW = availW / band.items.length;
          band.items.forEach((ev, idx) => {
            ev.leftPct = baseLeft + slotW * idx;
            ev.widthPct = slotW;
            ev.zIndex = isDoneGroup ? (2 + idx) : (3 + depth * 2 + idx);
            ev.isOverlapFront = isDoneGroup ? (idx > 0) : (depth > 0 || idx > 0);
            ev.col = idx;
            ev.cols = band.items.length;
            ev._depth = depth;
            placed.push(ev);
          });
        });
      });
      items.forEach((ev) => { delete ev._depth; });
    };
    sorted.forEach((ev) => {
      if (cluster.length && ev.startMin >= clusterMaxEnd) {
        flushCluster(cluster);
        cluster = [];
        clusterMaxEnd = -1;
      }
      cluster.push(ev);
      if (ev.endMin > clusterMaxEnd) clusterMaxEnd = ev.endMin;
    });
    flushCluster(cluster);
    return sorted;
  }

  function formatWeekMonthHeading(weekDays) {
    const isoA = String((weekDays && weekDays[0] && weekDays[0].iso) || "");
    const isoB = String((weekDays && weekDays[6] && weekDays[6].iso) || isoA);
    const parseIso = (iso) => {
      const m = iso.match(/^(\d{4})-(\d{2})-(\d{2})$/);
      return m ? { y: Number(m[1]), m: Number(m[2]) - 1 } : null;
    };
    const a = parseIso(isoA);
    const b = parseIso(isoB);
    if (!a) return "Неделя";
    const mA = GCAL_MONTHS_NOM[a.m] || "";
    if (!b || (a.y === b.y && a.m === b.m)) return `${mA} ${a.y}`;
    const mB = GCAL_MONTHS_NOM[b.m] || "";
    if (a.y === b.y) return `${mA} – ${mB} ${a.y}`;
    return `${mA} ${a.y} – ${mB} ${b.y}`;
  }

  function buildMiniMonthModel(anchorIso, weekDays, todayIso, activeIso, busyIsoSet) {
    const m = String(anchorIso || todayIso || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
    const baseDate = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12, 0, 0, 0) : new Date();
    const year = baseDate.getFullYear();
    const month = baseDate.getMonth();
    const firstOfMonth = new Date(year, month, 1, 12, 0, 0, 0);
    const firstDow = firstOfMonth.getDay();
    const startDelta = firstDow === 0 ? -6 : 1 - firstDow;
    const gridStart = new Date(year, month, 1 + startDelta, 12, 0, 0, 0);
    const weekSet = new Set((weekDays || []).map((d) => String((d && d.iso) || "")).filter(Boolean));
    const cells = [];
    for (let i = 0; i < 42; i++) {
      const cur = new Date(gridStart.getTime() + i * 86400000);
      const iso = `${cur.getFullYear()}-${String(cur.getMonth() + 1).padStart(2, "0")}-${String(cur.getDate()).padStart(2, "0")}`;
      cells.push({
        iso,
        day: cur.getDate(),
        inMonth: cur.getMonth() === month,
        isToday: iso === todayIso,
        isSelected: Boolean(activeIso && iso === activeIso),
        inWeek: weekSet.has(iso),
        hasLessons: Boolean(busyIsoSet && busyIsoSet.has(iso))
      });
    }
    return {
      monthLabel: `${GCAL_MONTHS_NOM[month] || ""} ${year}`,
      cells
    };
  }

  function renderMiniMonthHTML(opts) {
    opts = opts || {};
    const miniModel = opts.miniModel || { monthLabel: "", cells: [] };
    const wdLabels = Array.isArray(opts.wdLabels) ? opts.wdLabels : GCAL_MINI_WD;
    const stepAction = opts.stepAction || "";
    const jumpAction = opts.jumpAction || "";
    return `<div class="tc-gcal-mini" aria-label="Мини-календарь месяца">
      <div class="tc-gcal-mini-head">
        <b>${esc(miniModel.monthLabel)}</b>
        <div class="tc-gcal-mini-nav">
          <button type="button" data-a="${esc(stepAction)}" data-delta="-1" aria-label="Предыдущая неделя">‹</button>
          <button type="button" data-a="${esc(stepAction)}" data-delta="1" aria-label="Следующая неделя">›</button>
        </div>
      </div>
      <div class="tc-gcal-mini-grid is-wd">${wdLabels.map((wd) => `<span>${wd}</span>`).join("")}</div>
      <div class="tc-gcal-mini-grid">
        ${(miniModel.cells || []).map((cell) => {
          const cls = `tc-gcal-mini-day${cell.inMonth ? "" : " is-out"}${cell.inWeek ? " is-in-week" : ""}${cell.isToday ? " is-today" : ""}${cell.isSelected ? " is-selected" : ""}${cell.hasLessons ? " has-dot" : ""}`;
          return `<button type="button" class="${cls}" data-a="${esc(jumpAction)}" data-iso="${esc(cell.iso)}" aria-label="${esc(cell.iso)}">${cell.day}</button>`;
        }).join("")}
      </div>
    </div>`;
  }

  function renderWeekNavHTML(opts) {
    opts = opts || {};
    const extra = opts.resetExtraAttrs ? ` ${opts.resetExtraAttrs}` : "";
    return `<div class="tc-week-nav${opts.isPastWeek ? " is-past-week" : ""}" role="group" aria-label="${esc(opts.ariaLabel || "Выбор недели")}">
      <button type="button" class="tc-week-arrow" data-a="${esc(opts.stepAction)}" data-delta="-1" aria-label="Предыдущая неделя" title="Прошлая неделя">‹</button>
      <button type="button" class="tc-week-title-btn" data-a="${esc(opts.resetAction)}" data-w="0"${extra} title="Вернуться на эту неделю"><b>${esc(opts.weekTitle || "")}</b><span class="small muted">${esc(opts.weekRange || "")}</span></button>
      <button type="button" class="tc-week-arrow" data-a="${esc(opts.stepAction)}" data-delta="1" aria-label="Следующая неделя" title="Следующая неделя">›</button>
    </div>`;
  }

  function renderDaysStripHTML(opts) {
    opts = opts || {};
    const days = Array.isArray(opts.days) ? opts.days : [];
    return `<div class="study-week-days${opts.isPastWeek ? " is-past-week" : ""}" data-week-swipe="${esc(opts.swipeKey || "")}" role="group" aria-label="${esc(opts.ariaLabel || "Дни недели")}">
      ${days.map((d) => {
        const cls = `study-week-day-btn${d.isOn ? " on" : ""}${d.isToday ? " is-today" : ""}${d.count > 0 ? " has-lessons" : ""}${d.isPastDay ? " is-past" : ""}`;
        const extra = d.dataAttrs ? ` ${d.dataAttrs}` : "";
        return `<button type="button" class="${cls}" data-a="${esc(d.action)}"${extra} aria-pressed="${Boolean(d.isOn)}"${d.isToday ? ' title="Сегодня"' : ""}>
          <span class="swd-wd">${esc(d.wd)}</span>
          <span class="swd-num num">${esc(d.num)}</span>
          ${d.count > 0 ? `<span class="swd-cnt num">${d.count}</span>` : `<span class="swd-dot" aria-hidden="true"></span>`}
        </button>`;
      }).join("")}
    </div>`;
  }

  function renderGcalAddPopoverHTML(opts) {
    opts = opts || {};
    const fieldAttr = opts.inputDataAttr || "data-tc";
    const draftColor = opts.color || "blue";
    const locChoices = Array.isArray(opts.locationChoices) ? opts.locationChoices : [];
    const tabs = Array.isArray(opts.tabs) ? opts.tabs : [];
    if (opts.noteValue && typeof Promise === "function" && typeof document !== "undefined") {
      Promise.resolve().then(() => {
        if (typeof document.getElementById === "function") autoResizeGcalNote(document.getElementById("tc-add-note"));
      });
    }
    const editKey = String(opts.editKey || "").trim();
    const ariaLabel = editKey ? "Редактировать запись в календаре" : "Создать запись в календаре";
    return `<div class="tc-gcal-pop-wrap" id="tc-gcal-pop-wrap">
      <button type="button" class="tc-gcal-pop-backdrop" data-a="${esc(opts.closeAction)}" aria-label="Закрыть окно создания"></button>
      <form class="tc-gcal-pop is-side-${esc(opts.popSide || "right")}${opts.animateOpen ? " is-opening" : ""}" id="tc-gcal-pop" data-f="${esc(opts.formAction)}"${editKey ? ` data-edit-key="${esc(editKey)}"` : ""}${opts.popDragged ? ' data-dragged="1"' : ""}${opts.popStyle ? ` style="${esc(opts.popStyle)}"` : ""} role="dialog" aria-label="${ariaLabel}">
        <div class="tc-gcal-pop-head">
          <button type="button" class="tc-gcal-pop-drag" data-gcal-pop-drag="1" title="Перетащить окно" aria-label="Перетащить окно">
            <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M5 9h14M5 15h14"/></svg>
          </button>
          <button type="button" class="icon-btn sm tc-gcal-pop-close" data-a="${esc(opts.closeAction)}" aria-label="Закрыть">${icon("x")}</button>
        </div>
        <div class="tc-gcal-pop-title-wrap">
          <input class="tc-gcal-pop-title" id="tc-add-name" name="${esc(opts.titleName || "title")}" ${fieldAttr}="calAddTitle" value="${esc(opts.titleValue || "")}"${opts.titleRequired ? " required" : ""} maxlength="${Number(opts.titleMaxLen) || 80}" placeholder="${esc(opts.titlePlaceholder || "Добавьте название")}" autocomplete="off">
        </div>
        <div class="tc-gcal-pop-tabs" role="tablist" aria-label="Тип записи">
          ${tabs.map((t) => `<button type="button" class="tc-gcal-pop-tab${opts.activeTab === t.id ? " is-on" : ""}" data-a="${esc(t.action)}" data-type="${esc(t.id)}" role="tab" aria-selected="${opts.activeTab === t.id}">${esc(t.label)}</button>`).join("")}
        </div>
        <div class="tc-gcal-pop-rows">
          <div class="tc-gcal-pop-row is-time">
            <span class="tc-gcal-pop-ico" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/></svg></span>
            <div class="tc-gcal-pop-cell">
              <div class="tc-gcal-time-row">
                <span class="tc-gcal-pop-date">${opts.dateHTML || ""}</span>
                <div class="tc-gcal-time-pair">
                  <select class="tc-gcal-time-sel num" id="tc-add-hour" name="hour" ${fieldAttr}="calAddStart" aria-label="Время начала">
                    ${QUARTER_TIMES_START.map((t) => `<option value="${t}"${t === opts.startStr ? " selected" : ""}>${t}</option>`).join("")}
                  </select>
                  <span class="tc-gcal-time-dash">–</span>
                  <select class="tc-gcal-time-sel num" id="tc-add-end-hour" name="endHour" ${fieldAttr}="calAddEnd" aria-label="Время окончания">
                    ${QUARTER_TIMES_END.map((t) => `<option value="${t}"${t === opts.endStr ? " selected" : ""}>${t}</option>`).join("")}
                    ${QUARTER_TIMES_END_NEXT.map((item) => `<option value="${item.value}"${item.value === opts.endStr ? " selected" : ""}>${item.label}</option>`).join("")}
                  </select>
                </div>
              </div>
              <div class="tc-gcal-pop-sub">
                <span>${esc(opts.tzLabel || "")}</span>
                <span aria-hidden="true">·</span>
                <button type="button" class="tc-gcal-link-btn" data-a="${esc(opts.repeatAction)}">${opts.weekly ? "Повторяется каждую неделю" : "Не повторяется"}</button>
              </div>
            </div>
          </div>
          ${opts.extraRowsAfterTimeHTML || ""}
          <div class="tc-gcal-pop-row">
            <span class="tc-gcal-pop-ico is-video" aria-hidden="true">${icon("video")}</span>
            <div class="tc-gcal-pop-cell">
              <input class="tc-gcal-pop-inp" name="videoUrl" ${fieldAttr}="calAddVideo" value="${esc(opts.videoValue || "")}" maxlength="180" placeholder="Ссылка на видеовстречу">
            </div>
          </div>
          <div class="tc-gcal-pop-row">
            <span class="tc-gcal-pop-ico" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-6.5-5.7-6.5-11a6.5 6.5 0 1 1 13 0c0 5.3-6.5 11-6.5 11Z"/><circle cx="12" cy="10" r="2.2"/></svg></span>
            <div class="tc-gcal-pop-cell tc-gcal-pop-inline">
              <input class="tc-gcal-pop-inp" name="location" ${fieldAttr}="calAddLocation" value="${esc(opts.locationValue || "")}" maxlength="80" placeholder="${esc(opts.locationPlaceholder || "Добавить место")}">
              <div class="tc-gcal-pop-chips">
                ${locChoices.map((loc) => `<button type="button" class="chip-btn${opts.locationValue === loc ? " on" : ""}" data-a="${esc(opts.locationPickAction)}" data-val="${esc(loc)}">${esc(loc)}</button>`).join("")}
              </div>
            </div>
          </div>
          <div class="tc-gcal-pop-row">
            <span class="tc-gcal-pop-ico" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M4 7h16M4 12h16M4 17h10"/></svg></span>
            <div class="tc-gcal-pop-cell">
              <textarea class="tc-gcal-pop-inp tc-gcal-pop-ta" id="tc-add-note" name="note" ${fieldAttr}="calAddNote" rows="1" maxlength="500" placeholder="${esc(opts.notePlaceholder || "Добавить описание")}">${esc(opts.noteValue || "")}</textarea>
            </div>
          </div>
          <div class="tc-gcal-pop-row">
            <span class="tc-gcal-pop-ico" aria-hidden="true">${icon("cal")}</span>
            <div class="tc-gcal-pop-cell">
              <div class="tc-gcal-owner-row">
                <span class="tc-gcal-owner-name">${esc(opts.ownerName || "")}</span>
                <span class="tc-gcal-owner-dot is-clr-${esc(draftColor)}" aria-hidden="true"></span>
                <div class="tc-gcal-color-dots" role="group" aria-label="Цвет в календаре">
                  ${GCAL_COLOR_CHOICES.map((c) => `<button type="button" class="tc-gcal-cdot is-clr-${c.id}${draftColor === c.id ? " is-on" : ""}" data-a="${esc(opts.colorAction)}" data-color="${c.id}" aria-label="${c.label}" aria-pressed="${draftColor === c.id}"></button>`).join("")}
                </div>
              </div>
              ${opts.ownerFooterHTML || ""}
            </div>
          </div>
        </div>
        <div class="tc-gcal-pop-foot">
          ${opts.footerLeftHTML ? `<div class="tc-gcal-pop-foot-left">${opts.footerLeftHTML}</div>` : ""}
          <div class="tc-gcal-pop-foot-right">
            <button type="button" class="btn ghost sm" data-a="${esc(opts.closeAction)}">Отмена</button>
            <button type="submit" class="btn primary sm tc-gcal-pop-save">Сохранить</button>
          </div>
        </div>
      </form>
    </div>`;
  }

  function renderGcalWeekGridHTML(opts) {
    opts = opts || {};
    const cols = Array.isArray(opts.cols) ? opts.cols : [];
    const gridHours = Array.isArray(opts.gridHours) ? opts.gridHours : [];
    const tzOptions = Array.isArray(opts.tzOptions) ? opts.tzOptions : [];
    const HOUR_H = Number(opts.hourH) || 60;
    const startHour = Number(opts.startHour) || 0;
    const endHour = Number(opts.endHour) || 24;
    const draft = opts.draft || null;
    const selectedEvKey = String(opts.selectedEvKey || "");
    const tzAttr = opts.tzDataAttr || "data-tc";

    return `<div class="tc-gcal-desktop" id="${esc(opts.id || "tc-gcal-week")}">
      <aside class="tc-gcal-aside" aria-label="Навигация и фильтры календаря">
        ${opts.asideHTML || ""}
      </aside>
      <div class="tc-gcal-grid-wrap">
        <div class="tc-gcal-scroll">
          <div class="tc-gcal-head">
            <div class="tc-gcal-tz" title="Часовой пояс расписания">
              <select class="tc-gcal-tz-sel num" ${tzAttr}="timezone" aria-label="Часовой пояс расписания">
                ${tzOptions.map((tz) => `<option value="${esc(tz.id)}"${tz.id === opts.activeTz ? " selected" : ""}>${esc(tz.id)}</option>`).join("")}
              </select>
            </div>
            ${cols.map((col, colIdx) => {
              const d = col.day || {};
              const hdCls = `tc-gcal-day-hd${col.isToday ? " is-today" : ""}${col.isSelected ? " is-selected" : ""}${col.isPast ? " is-past" : ""}`;
              const extra = typeof opts.dayHeaderAttrsFn === "function" ? opts.dayHeaderAttrsFn(col, colIdx) : "";
              return `<button type="button" class="${hdCls}" data-a="${esc(opts.dayHeaderAction)}"${extra ? " " + extra : ""} aria-pressed="${Boolean(col.isSelected)}">
                <span class="tc-gcal-wd">${esc(String(d.wd || "").toUpperCase())}</span>
                <span class="tc-gcal-num num">${esc(d.num)}</span>
              </button>`;
            }).join("")}
          </div>
          <div class="tc-gcal-body" style="height:${Number(opts.gridTotalH) || (gridHours.length * HOUR_H)}px">
            <div class="tc-gcal-times" aria-hidden="true">
              ${gridHours.map((hStr, idx) => `<div class="tc-gcal-time-lbl num">${idx === 0 ? "" : esc(hStr)}<span class="tc-gcal-q-ticks" aria-hidden="true"></span>${idx === gridHours.length - 1 ? `<span class="tc-gcal-end-lbl">24:00</span>` : ""}</div>`).join("")}
            </div>
            ${cols.map((col, colIdx) => {
              const d = col.day || {};
              const cellsHtml = gridHours.map((hStr) => `<button type="button" class="tc-gcal-cell" data-a="${esc(opts.cellAction)}" data-dow="${esc(col.dowStr)}" data-iso="${esc(d.iso || "")}" data-col-idx="${colIdx}" data-hour="${esc(hStr)}" title="Нажмите или потяните, чтобы создать на ${esc(d.shortLabel)} (шаг 15 мин)"><span class="tc-gcal-cell-hint num">+ ${esc(hStr)}</span></button>`).join("");
              const nowHtml = (col.isToday && opts.showNowLine !== false) ? `<div class="tc-gcal-now-line" style="top:${Number(opts.nowTopPx) || 0}px" aria-hidden="true"></div>` : "";
              const isDraftCol = Boolean(draft && typeof opts.isDraftColFn === "function" && opts.isDraftColFn(col, colIdx));
              const isDraftNextCol = Boolean(draft && Number(draft.overflowEndMin) > 0 && typeof opts.isDraftNextColFn === "function" && opts.isDraftNextColFn(col, colIdx));
              const draftHtml = isDraftCol
                ? `<div class="tc-gcal-draft-ev is-clr-${esc(draft.color || "blue")}${draft.heightPx < 42 ? " is-compact" : ""}${Number(draft.overflowEndMin) > 0 ? " is-spans-next" : ""}" id="tc-gcal-draft-ev" style="top:${draft.topPx}px;height:${draft.heightPx}px">
                    <span class="tc-gcal-ev-title">${esc(draft.title || "(Без названия)")}</span>
                    <span class="tc-gcal-ev-time num">${esc(draft.timeLabel || `${draft.startStr} – ${draft.endStr}`)}</span>
                    <span class="tc-gcal-draft-resize" data-gcal-resize="1" data-gcal-resize-part="start" title="Потяните, чтобы изменить длительность (шаг 15 мин)"></span>
                  </div>`
                : (isDraftNextCol
                  ? `<div class="tc-gcal-draft-ev is-cont-from-prev is-clr-${esc(draft.color || "blue")}${Number(draft.nextHeightPx) < 42 ? " is-compact" : ""}" id="tc-gcal-draft-ev-next" style="top:0px;height:${Number(draft.nextHeightPx) || 15}px">
                      <span class="tc-gcal-ev-title">${esc(draft.title || "(Без названия)")}</span>
                      <span class="tc-gcal-ev-time num">00:00 – ${esc(draft.nextEndStr || "01:00")}</span>
                      <span class="tc-gcal-draft-resize" data-gcal-resize="1" data-gcal-resize-part="next" title="Потяните, чтобы изменить длительность (шаг 15 мин)"></span>
                    </div>`
                  : "");
              const evsHtml = (col.events || []).map((ev) => {
                const topPx = Math.max(1, Math.round(((ev.startMin - startHour * 60) / 60) * HOUR_H) + 1);
                const heightPx = Math.max(15, Math.round(((ev.endMin - ev.startMin) / 60) * HOUR_H) - 2);
                const wPct = Number.isFinite(ev.widthPct) ? ev.widthPct : (100 / Math.max(1, ev.cols || 1));
                const lPct = Number.isFinite(ev.leftPct) ? ev.leftPct : (wPct * (ev.col || 0));
                const zIdx = Number.isFinite(ev.zIndex) ? ev.zIndex : 3;
                const isSel = selectedEvKey === ev.key;
                const clrClass = ev.color ? ` is-clr-${ev.color}` : "";
                const cls = `tc-gcal-ev is-${ev.kind}${clrClass}${ev.spansNext ? " is-spans-next" : ""}${ev.fromPrev ? " is-cont-from-prev" : ""}${ev.isOverlapFront ? " is-overlap-front" : ""}${ev.isTask ? " is-task" : ""}${ev.isDone ? " is-done" : ""}${ev.isPast ? " is-past" : ""}${ev.isCancelled ? " is-cancelled" : ""}${ev.hasConflict ? " is-conflict" : ""}${isSel ? " is-selected" : ""}`;
                const compactClass = heightPx < 42 ? " is-compact" : "";
                const evExtra = typeof opts.eventAttrsFn === "function" ? opts.eventAttrsFn(col, ev) : "";
                const canResize = typeof opts.canResizeFn === "function" ? opts.canResizeFn(ev) : true;
                return `<button type="button" class="${cls}${compactClass}" data-a="${esc(opts.eventAction)}"${evExtra ? " " + evExtra : ""} style="top:${topPx}px;height:${heightPx}px;left:calc(${lPct.toFixed(2)}% + 2px);width:calc(${wPct.toFixed(2)}% - 4px);z-index:${zIdx}" title="${esc(ev.title + " · " + ev.timeLabel + (ev.meta ? " · " + ev.meta : ""))}">
                  <span class="tc-gcal-ev-title">${esc(ev.title)}</span>
                  <span class="tc-gcal-ev-time num">${esc(ev.timeLabel)}</span>
                  ${ev.meta && heightPx >= 64 ? `<span class="tc-gcal-ev-meta">${esc(ev.meta)}</span>` : ""}
                  ${isSel && canResize ? `<span class="tc-gcal-ev-resize" data-gcal-ev-resize="1" title="Потяните снизу, чтобы изменить длительность (шаг 15 мин)"></span>` : ""}
                </button>`;
              }).join("");
              return `<div class="tc-gcal-col${col.isToday ? " is-today" : ""}${col.isSelected ? " is-selected" : ""}${col.isPast ? " is-past" : ""}" data-col-dow="${esc(col.dowStr)}" data-col-iso="${esc(d.iso || "")}" data-col-idx="${colIdx}" data-start-hour="${startHour}" data-end-hour="${endHour}" data-hour-h="${HOUR_H}">
                ${cellsHtml}
                <div class="tc-gcal-hover-slot num" aria-hidden="true"></div>
                ${nowHtml}
                ${evsHtml}
                ${draftHtml}
              </div>`;
            }).join("")}
          </div>
        </div>
      </div>
    </div>`;
  }

  EGE.gcal = {
    GCAL_MONTHS_NOM,
    GCAL_MINI_WD,
    GCAL_COLOR_CHOICES,
    MAX_END_MIN,
    QUARTER_TIMES_START,
    QUARTER_TIMES_END,
    QUARTER_TIMES_END_NEXT,
    INSPECTOR_W_DEFAULT: 340,
    INSPECTOR_W_MIN: 260,
    INSPECTOR_W_MAX: 560,
    INSPECTOR_COLLAPSE_THRESHOLD: 190,
    parseTimeToMinutes,
    parseEndTimeToMinutes,
    formatMinutesToHHMM,
    formatEndValue,
    formatEndLabel,
    formatRangeLabel,
    snapToQuarter,
    snapToQuarterRange,
    capFirstStr,
    parseUtcOffsetMin,
    todayIsoInTz,
    shiftRangeByTz,
    buildNeighborDay,
    calEventMatchesDay,
    layoutOverlapEvents,
    formatWeekMonthHeading,
    buildMiniMonthModel,
    renderMiniMonthHTML,
    renderWeekNavHTML,
    renderDaysStripHTML,
    renderGcalAddPopoverHTML,
    renderGcalWeekGridHTML
  };

  const INSPECTOR_W_LS = "vektor-ege:gcal-inspector-w";
  const INSPECTOR_W_DEFAULT = 340;
  const INSPECTOR_W_MIN = 260;
  const INSPECTOR_W_MAX = 560;
  const INSPECTOR_COLLAPSE_THRESHOLD = 190;

  function clampInspectorWidth(px, shellWidth) {
    const raw = Number(px);
    const maxByShell = Number(shellWidth) > 0
      ? Math.max(INSPECTOR_W_MIN, Math.min(INSPECTOR_W_MAX, Math.floor(Number(shellWidth) - 360)))
      : INSPECTOR_W_MAX;
    return Math.max(INSPECTOR_W_MIN, Math.min(maxByShell, Math.round(Number.isFinite(raw) ? raw : INSPECTOR_W_DEFAULT)));
  }

  function readInspectorWidth() {
    try {
      if (typeof localStorage === "undefined") return INSPECTOR_W_DEFAULT;
      const raw = localStorage.getItem(INSPECTOR_W_LS);
      const n = raw ? Number(raw) : NaN;
      return Number.isFinite(n) ? clampInspectorWidth(n) : INSPECTOR_W_DEFAULT;
    } catch (e) {
      return INSPECTOR_W_DEFAULT;
    }
  }

  function applyInspectorWidth(shellEl, px, persist) {
    const shellW = (shellEl && typeof shellEl.getBoundingClientRect === "function")
      ? (Number(shellEl.getBoundingClientRect().width) || 0)
      : 0;
    const w = clampInspectorWidth(px, shellW);
    try {
      if (shellEl && shellEl.style && typeof shellEl.style.setProperty === "function") {
        shellEl.style.setProperty("--gcal-inspector-w", `${w}px`);
      }
      const resizer = (shellEl && typeof shellEl.querySelector === "function")
        ? shellEl.querySelector('[data-gcal-resizer="1"]')
        : null;
      if (resizer && typeof resizer.setAttribute === "function") {
        resizer.setAttribute("aria-valuenow", String(w));
      }
      if (persist && typeof localStorage !== "undefined") {
        if (w === INSPECTOR_W_DEFAULT) localStorage.removeItem(INSPECTOR_W_LS);
        else localStorage.setItem(INSPECTOR_W_LS, String(w));
      }
    } catch (e) { /* игнор */ }
    return w;
  }

  function renderGcalResizerHTML(closeAction) {
    const w = readInspectorWidth();
    const act = closeAction || "tc-gcal-inspector-close";
    return `<div class="tc-gcal-resizer" data-gcal-resizer="1" data-gcal-close-action="${esc(act)}" role="separator" aria-orientation="vertical" aria-label="Изменить ширину панели дня" aria-valuemin="${INSPECTOR_W_MIN}" aria-valuemax="${INSPECTOR_W_MAX}" aria-valuenow="${w}" tabindex="0" title="Потяните влево или вправо (сильно вправо — скрыть, двойной клик — сбросить)"><span class="tc-gcal-resizer-grip" aria-hidden="true"></span></div>`;
  }

  function closeInspectorByAction(closeAction) {
    if (closeAction === "study-gcal-inspector-close") {
      if (EGE.views && EGE.views.marketplace && typeof EGE.views.marketplace.handleAction === "function") {
        EGE.views.marketplace.handleAction("study-gcal-inspector-close");
      }
    } else if (EGE.views && EGE.views.tutorCabinet && typeof EGE.views.tutorCabinet.handleAction === "function") {
      EGE.views.tutorCabinet.handleAction("tc-gcal-inspector-close");
    }
  }

  let _inspectorDrag = null;
  let _inspectorResizerBound = false;

  function bindGcalInspectorResizer() {
    if (_inspectorResizerBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return;
    _inspectorResizerBound = true;

    function endDrag(commit) {
      if (!_inspectorDrag) return;
      const drag = _inspectorDrag;
      _inspectorDrag = null;
      try {
        if (document.body && document.body.classList) {
          document.body.classList.remove("tc-gcal-is-resizing-inspector");
        }
        if (drag.resizer && drag.resizer.classList) drag.resizer.classList.remove("is-dragging");
        if (drag.shell && drag.shell.classList) drag.shell.classList.remove("is-inspector-will-collapse");
        if (drag.resizer && typeof drag.resizer.releasePointerCapture === "function" && drag.pointerId != null) {
          if (typeof drag.resizer.hasPointerCapture !== "function" || drag.resizer.hasPointerCapture(drag.pointerId)) {
            drag.resizer.releasePointerCapture(drag.pointerId);
          }
        }
      } catch (e) { /* игнор */ }
      if (!commit) {
        if (drag.shell && drag.shell.style && typeof drag.shell.style.setProperty === "function") {
          drag.shell.style.setProperty("--gcal-inspector-w", `${drag.startW}px`);
        }
        return;
      }
      if (drag.willCollapse) {
        if (drag.shell && drag.shell.style && typeof drag.shell.style.setProperty === "function") {
          drag.shell.style.setProperty("--gcal-inspector-w", `${drag.startW}px`);
        }
        closeInspectorByAction(drag.closeAction);
      } else {
        applyInspectorWidth(drag.shell, drag.lastW, true);
      }
    }

    document.addEventListener("pointerdown", (e) => {
      if (!e || (e.pointerType === "mouse" && e.button !== 0)) return;
      if (typeof window !== "undefined" && window.innerWidth && window.innerWidth < 900) return;
      const target = e.target && typeof e.target.closest === "function" ? e.target : null;
      const resizer = target && target.closest('[data-gcal-resizer="1"]');
      if (!resizer) return;
      const shell = resizer.closest(".tc-gcal-shell.has-inspector");
      if (!shell) return;
      if (typeof e.preventDefault === "function") e.preventDefault();
      if (typeof e.stopPropagation === "function") e.stopPropagation();
      const curW = readInspectorWidth();
      _inspectorDrag = {
        pointerId: e.pointerId,
        resizer,
        shell,
        closeAction: (resizer.dataset && resizer.dataset.gcalCloseAction) || "tc-gcal-inspector-close",
        startW: curW,
        lastW: curW,
        willCollapse: false
      };
      try {
        if (typeof resizer.setPointerCapture === "function" && e.pointerId != null) {
          resizer.setPointerCapture(e.pointerId);
        }
        if (document.body && document.body.classList) document.body.classList.add("tc-gcal-is-resizing-inspector");
        if (resizer.classList) resizer.classList.add("is-dragging");
      } catch (err) { /* игнор */ }
    }, { passive: false });

    document.addEventListener("pointermove", (e) => {
      if (!_inspectorDrag) return;
      if (_inspectorDrag.pointerId != null && e.pointerId != null && e.pointerId !== _inspectorDrag.pointerId) return;
      if (typeof e.preventDefault === "function") e.preventDefault();
      const rect = typeof _inspectorDrag.shell.getBoundingClientRect === "function"
        ? _inspectorDrag.shell.getBoundingClientRect()
        : null;
      if (!rect) return;
      const rawW = Math.round(Number(rect.right) - (Number(e.clientX) || 0));
      if (rawW < INSPECTOR_COLLAPSE_THRESHOLD) {
        _inspectorDrag.willCollapse = true;
        if (_inspectorDrag.shell.classList) _inspectorDrag.shell.classList.add("is-inspector-will-collapse");
        if (_inspectorDrag.shell.style && typeof _inspectorDrag.shell.style.setProperty === "function") {
          _inspectorDrag.shell.style.setProperty("--gcal-inspector-w", `${Math.max(120, rawW)}px`);
        }
        return;
      }
      _inspectorDrag.willCollapse = false;
      if (_inspectorDrag.shell.classList) _inspectorDrag.shell.classList.remove("is-inspector-will-collapse");
      _inspectorDrag.lastW = applyInspectorWidth(_inspectorDrag.shell, rawW, false);
    }, { passive: false });

    document.addEventListener("pointerup", (e) => {
      if (_inspectorDrag && (_inspectorDrag.pointerId == null || e.pointerId == null || e.pointerId === _inspectorDrag.pointerId)) {
        endDrag(true);
      }
    });

    document.addEventListener("pointercancel", () => {
      endDrag(false);
    });

    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("blur", () => {
        endDrag(false);
      });
    }

    document.addEventListener("dblclick", (e) => {
      const target = e && e.target && typeof e.target.closest === "function" ? e.target : null;
      const resizer = target && target.closest('[data-gcal-resizer="1"]');
      if (!resizer) return;
      const shell = resizer.closest(".tc-gcal-shell.has-inspector");
      if (!shell) return;
      applyInspectorWidth(shell, INSPECTOR_W_DEFAULT, true);
    });

    document.addEventListener("keydown", (e) => {
      if (_inspectorDrag && e && e.key === "Escape") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        endDrag(false);
        return;
      }
      const target = e && e.target && typeof e.target.closest === "function" ? e.target : null;
      const resizer = target && target.closest('[data-gcal-resizer="1"]');
      if (!resizer) return;
      const shell = resizer.closest(".tc-gcal-shell.has-inspector");
      if (!shell) return;
      const closeAction = (resizer.dataset && resizer.dataset.gcalCloseAction) || "tc-gcal-inspector-close";
      if (e.key === "ArrowLeft") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        applyInspectorWidth(shell, readInspectorWidth() + 20, true);
      } else if (e.key === "ArrowRight") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        const cur = readInspectorWidth();
        if (cur <= INSPECTOR_W_MIN) closeInspectorByAction(closeAction);
        else applyInspectorWidth(shell, cur - 20, true);
      } else if (e.key === "Home" || e.key === "Enter") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        applyInspectorWidth(shell, INSPECTOR_W_DEFAULT, true);
      } else if (e.key === "Escape") {
        if (typeof e.preventDefault === "function") e.preventDefault();
        closeInspectorByAction(closeAction);
      }
    });
    document.addEventListener("input", (e) => {
      const target = e && e.target;
      if (target && target.id === "tc-add-note") autoResizeGcalNote(target);
    });
  }

  function autoResizeGcalNote(el) {
    if (!el || !el.style) return;
    el.style.height = "auto";
    const sh = Number(el.scrollHeight) || 32;
    const nextH = Math.min(180, Math.max(32, sh));
    el.style.height = `${nextH}px`;
    el.style.overflowY = sh > 180 ? "auto" : "hidden";
  }

  Object.assign(EGE.gcal, {
    readInspectorWidth,
    clampInspectorWidth,
    applyInspectorWidth,
    renderGcalResizerHTML,
    bindGcalInspectorResizer,
    autoResizeGcalNote
  });
  bindGcalInspectorResizer();
})();
