/* Дашборд ИИ-аналитики, оркестратора, дневных трат и умного пула ключей (/admin -> admin-ai). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const { esc = (s) => String(s == null ? "" : s) } = EGE.utils || {};

  function monotonePath(pts) {
    if (EGE.charts && typeof EGE.charts.monotoneCubicPath === "function") {
      return EGE.charts.monotoneCubicPath(pts);
    }
    if (!pts || !pts.length) return "";
    return pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(2)} ${p.y.toFixed(2)}`).join(" ");
  }

  function fmtCompactNum(v) {
    const n = Number(v) || 0;
    const abs = Math.abs(n);
    if (abs >= 1e9) return (n / 1e9).toFixed(2).replace(/\.00$/, "") + "B";
    if (abs >= 1e6) return (n / 1e6).toFixed(2).replace(/\.00$/, "") + "M";
    if (abs >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "K";
    return Math.round(n).toLocaleString("ru-RU");
  }

  function fmtMoney(usd, rub, currency) {
    const cur = currency === "usd" ? "usd" : "rub";
    if (cur === "usd") {
      const val = Number(usd) || 0;
      const digits = Math.abs(val) < 1 && val !== 0 ? 4 : 2;
      return "$" + val.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    }
    const r = Number(rub) || 0;
    const digits = Math.abs(r) > 0 && Math.abs(r) < 10 ? 2 : 0;
    return r.toLocaleString("ru-RU", { minimumFractionDigits: digits, maximumFractionDigits: digits }) + " ₽";
  }

  function niceAxisMax(rawMax) {
    const v = Number(rawMax) || 0;
    if (v <= 0) return 10;
    const exp = Math.floor(Math.log10(v));
    const base = Math.pow(10, exp);
    const frac = v / base;
    let nice = 10;
    if (frac <= 1.2) nice = 1.2;
    else if (frac <= 1.5) nice = 1.5;
    else if (frac <= 2) nice = 2;
    else if (frac <= 2.5) nice = 2.5;
    else if (frac <= 4) nice = 4;
    else if (frac <= 5) nice = 5;
    else if (frac <= 8) nice = 8;
    return nice * base;
  }

  function fmtAxisTick(val, mode, currency) {
    if (mode === "tokens") return fmtCompactNum(val);
    if (mode === "calls") return val >= 1000 ? fmtCompactNum(val) : String(Math.round(val));
    if (currency === "usd") {
      return "$" + (val >= 10 ? Math.round(val) : Number(val).toFixed(val < 1 && val > 0 ? 2 : 1));
    }
    return val >= 1000 ? fmtCompactNum(val) + " ₽" : Math.round(val) + " ₽";
  }

  function formatDateTimeShort(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return String(iso).slice(0, 16);
      return d.toLocaleString("ru-RU", { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
    } catch (e) {
      return String(iso).slice(0, 16);
    }
  }

  function tickIndices(n, maxTicks) {
    if (n <= 0) return [];
    const cap = Math.max(2, maxTicks || 8);
    if (n <= cap) return Array.from({ length: n }, (_, i) => i);
    const step = Math.ceil((n - 1) / (cap - 1));
    const out = [0];
    for (let i = step; i < n - 1; i += step) {
      if (n - 1 - i >= Math.max(1, Math.ceil(step * 0.85))) out.push(i);
    }
    out.push(n - 1);
    return out;
  }

  function quotaModeBadge(mode) {
    const map = {
      exact: ["Точный баланс", "is-good"],
      estimated: ["Оценка по аналогам", "is-warn"],
      unknown: ["Квота скрыта", "is-muted"],
      exhausted: ["Исчерпан", "is-bad"],
      disabled: ["Выкл", "is-muted"],
      invalid: ["Невалиден", "is-bad"]
    };
    const pair = map[mode] || [mode || "—", "is-muted"];
    return `<span class="adm-ai-badge ${pair[1]}">${esc(pair[0])}</span>`;
  }

  function keyStateBadge(st) {
    const map = {
      healthy: ["Доступен", "is-good"],
      degraded: ["Нагрузка 429", "is-warn"],
      cooldown: ["Cooldown 429", "is-warn"],
      exhausted: ["Исчерпан", "is-bad"],
      disabled: ["Отключён", "is-muted"],
      invalid: ["Ошибка 401/403", "is-bad"]
    };
    const pair = map[st] || [st || "—", "is-muted"];
    return `<span class="adm-ai-badge ${pair[1]}">${esc(pair[0])}</span>`;
  }

  const POOL_ORDER = ["free", "paid", "decision"];
  const POOL_META = {
    free: {
      label: "Бесплатные модели",
      shortLabel: "Бесплатные",
      hint: "Free-модели оркестратора (gemma-4-31b-it, gemini-3.1-flash-lite, OpenRouter :free и др.)."
    },
    paid: {
      label: "Платные модели",
      shortLabel: "Платные",
      hint: "Тарифы Старт / Про / Максимум (OpenAI, Claude, Gemini, DeepSeek, OneKey, New-API)."
    },
    decision: {
      label: "Gemini Decision 1",
      shortLabel: "Decision 1",
      hint: "Быстрый роутер Decision 1 (ключи AIza... крутятся по кругу и сразу уходят в свалку при 401/402/лимите)."
    }
  };

  function poolBadge(pool, customLabel) {
    const p = POOL_META[pool] ? pool : "paid";
    const lbl = customLabel || POOL_META[p].label;
    return `<span class="adm-ai-pool-badge is-${esc(p)}">${esc(lbl)}</span>`;
  }

  function ensureVaultState(state) {
    if (!state) {
      return {
        pool: "paid",
        rawText: "",
        baseUrl: "",
        models: "",
        label: "",
        probe: true,
        poolFilter: "all",
        busy: false,
        preview: null,
        lastResult: null
      };
    }
    if (!state.aiVault) {
      state.aiVault = {
        pool: "paid",
        rawText: "",
        baseUrl: "",
        models: "",
        label: "",
        probe: true,
        poolFilter: "all",
        busy: false,
        preview: null,
        lastResult: null
      };
    }
    return state.aiVault;
  }

  function inferClientProvider(tok, lineCtx, pool) {
    if (tok.startsWith("AIza")) return "Google Gemini";
    if (tok.startsWith("sk-or-")) return "OpenRouter";
    if (tok.startsWith("sk-ant-")) return "Anthropic Claude";
    if (tok.startsWith("gsk_")) return "Groq";
    if (tok.startsWith("xai-")) return "xAI Grok";
    const ctx = String(lineCtx || "").toLowerCase();
    if (ctx.includes("deepseek")) return "DeepSeek";
    if (ctx.includes("onekey")) return "OneKey AI";
    if (ctx.includes("new-api") || ctx.includes("newapi")) return "New-API";
    if (ctx.includes("gigachat")) return "GigaChat";
    if (pool === "decision") return "Google Gemini";
    if (tok.startsWith("sk-")) return "OpenAI";
    return "API-ключ";
  }

  function detectClientKeysSummary(rawText, pool) {
    const src = String(rawText || "");
    if (!src.trim()) return { count: 0, providers: [], samples: [] };
    const found = new Set();
    const providers = new Set();
    const samples = [];

    const addToken = (tok, ctx) => {
      const clean = String(tok || "").trim().replace(/^["'`]+|["'`,;]+$/g, "");
      if (clean.length < 16 || /^https?:\/\//i.test(clean)) return;
      if (found.has(clean)) return;
      found.add(clean);
      const prov = inferClientProvider(clean, ctx, pool);
      providers.add(prov);
      if (samples.length < 6) {
        samples.push({
          masked: clean.length > 8 ? `${clean.slice(0, 4)}...${clean.slice(-4)}` : "****",
          provider: prov
        });
      }
    };

    const reStd = /\b(?:AIza[0-9A-Za-z_-]{20,}|sk-or-(?:v1-)?[0-9A-Za-z_-]{16,}|sk-ant-[0-9A-Za-z_-]{16,}|gsk_[0-9A-Za-z_-]{16,}|xai-[0-9A-Za-z_-]{16,}|sk-[0-9A-Za-z_-]{16,})\b/g;
    src.split(/\r?\n/).forEach((line) => {
      const trimmed = line.trim();
      if (!trimmed || trimmed.startsWith("#")) return;
      let m;
      reStd.lastIndex = 0;
      let matchedLine = false;
      while ((m = reStd.exec(trimmed)) !== null) {
        addToken(m[0], trimmed);
        matchedLine = true;
      }
      if (!matchedLine && /=/.test(trimmed)) {
        const eqIdx = trimmed.indexOf("=");
        const rhs = trimmed.slice(eqIdx + 1).trim();
        if (rhs.length >= 16 && !/\s/.test(rhs) && !/^https?:\/\//i.test(rhs)) {
          addToken(rhs, trimmed);
        }
      } else if (!matchedLine && /\|/.test(trimmed)) {
        trimmed.split("|").forEach((part) => {
          const p = part.trim();
          if (p.length >= 16 && !/^https?:\/\//i.test(p) && !/\s/.test(p)) addToken(p, trimmed);
        });
      }
    });

    return {
      count: found.size,
      providers: Array.from(providers),
      samples
    };
  }

  function renderLivePreviewHTML(rawText, pool, serverPreview) {
    if (serverPreview && Array.isArray(serverPreview.items)) {
      if (!serverPreview.items.length) {
        return `<span class="small" style="color:var(--bad)">Вставленный текст не содержит распознаваемых ключей.</span>`;
      }
      return `<div class="adm-ai-preview-chips">
        <span class="small"><b>Разбор сервера:</b> найдено ${serverPreview.items.length}${serverPreview.duplicates ? ` · дубликатов: ${serverPreview.duplicates}` : ""}</span>
        ${serverPreview.items.map((it) => {
          const mods = Array.isArray(it.models) && it.models.length ? ` · ${it.models.slice(0, 2).join(", ")}` : "";
          const dup = it.duplicate ? ` (уже в пуле${it.existingStatus === "trash" ? " — свалка" : ""})` : "";
          return `<span class="adm-ai-tag${it.duplicate ? " is-dup" : ""}">${esc(it.providerLabel || it.provider)}: ${esc(it.keyMasked)}${esc(mods)}${esc(dup)}</span>`;
        }).join("")}
      </div>`;
    }
    const local = detectClientKeysSummary(rawText, pool);
    if (!local.count) {
      return `<span class="small muted">Поддерживаются любые форматы: списки построчно или через запятую, строки <code>.env</code> (<code>OPENAI_API_KEY=...</code>), <code>Bearer ...</code>, <code>https://endpoint | ключ</code> и JSON.</span>`;
    }
    return `<div class="adm-ai-preview-chips">
      <span class="small" style="color:var(--confirm)"><b>Распознано ключей: ${local.count}</b> (${esc(local.providers.join(", "))})</span>
      ${local.samples.map((sm) => `<span class="adm-ai-tag">${esc(sm.provider)}: ${esc(sm.masked)}</span>`).join("")}
      ${local.count > local.samples.length ? `<span class="adm-ai-tag">+${local.count - local.samples.length}</span>` : ""}
    </div>`;
  }

  function confidenceBadge(conf) {
    const map = {
      exact: ["Точный прогноз остатка", "is-good"],
      hybrid: ["Гибридный прогноз (часть квот скрыта)", "is-accent"],
      estimated: ["Оценка по истории исчерпания", "is-warn"],
      health_only: ["Контроль здоровья (квоты провайдерами скрыты)", "is-muted"],
      none: ["Нет активных ключей", "is-bad"]
    };
    const pair = map[conf] || [conf || "—", "is-muted"];
    return `<span class="adm-ai-badge ${pair[1]}">${esc(pair[0])}</span>`;
  }

  function renderChartLegendHTML(modelList, selectedModel) {
    const sel = String(selectedModel || "all");
    if (!modelList || !modelList.length) return "";
    return `<div class="adm-ai-legend">${modelList.map((m) => {
      const picked = sel === m.id;
      return `<button type="button" class="adm-ai-legend-item${picked ? " is-picked" : ""}" data-a="adm-ai-pick-model" data-model="${esc(m.id)}" aria-pressed="${picked ? "true" : "false"}"><i style="background:${esc(m.color)}"></i><span>${esc(m.id)}</span></button>`;
    }).join("")}</div>`;
  }

  function renderStackedDistChart(ts, models, opts) {
    const buckets = Array.isArray(ts && ts.buckets) ? ts.buckets : [];
    const modelList = Array.isArray(models) ? models : [];
    if (!buckets.length) return `<div class="adm-empty"><b>Нет временных точек</b></div>`;

    const metric = opts.metric === "tokens" ? "tokens" : "cost";
    const cur = opts.currency === "usd" ? "usd" : "rub";
    const chartType = opts.chartType === "area" ? "area" : "bar";
    const selectedModel = String(opts.selectedModel || "all");
    const activeIdx = Number.isInteger(opts.activeIdx) && opts.activeIdx >= 0 && opts.activeIdx < buckets.length
      ? opts.activeIdx
      : -1;

    const bucketValueFor = (b, mId) => {
      const bm = b && b.byModel && b.byModel[mId];
      if (!bm) return 0;
      if (metric === "tokens") return Number(bm.tokens) || 0;
      return cur === "usd" ? (Number(bm.costUsd) || 0) : (Number(bm.costRub) || 0);
    };
    const bucketTotal = (b) => {
      if (metric === "tokens") return Number(b.totalTokens) || 0;
      return cur === "usd" ? (Number(b.totalCostUsd) || 0) : (Number(b.totalCostRub) || 0);
    };

    const maxRaw = Math.max(0, ...buckets.map(bucketTotal));
    const yMax = niceAxisMax(maxRaw);

    const W = 760;
    const H = 232;
    const padL = 56;
    const padR = 16;
    const padT = 18;
    const padB = 30;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const plotBottom = padT + plotH;
    const n = buckets.length;
    const slotW = plotW / Math.max(1, n);

    const gridSvg = [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const gy = (plotBottom - f * plotH).toFixed(1);
      const val = yMax * f;
      return `<line class="adm-ai-grid-line" x1="${padL}" y1="${gy}" x2="${W - padR}" y2="${gy}"/>
        <text class="adm-ai-axis-txt" x="${padL - 8}" y="${Number(gy) + 3.5}" text-anchor="end">${esc(fmtAxisTick(val, metric, cur))}</text>`;
    }).join("");

    const xTicks = tickIndices(n, n > 16 ? 8 : 10);
    const xLabelsSvg = xTicks.map((idx) => {
      const b = buckets[idx];
      if (!b) return "";
      const cx = (padL + (idx + 0.5) * slotW).toFixed(2);
      const anchor = idx === 0 && n > 8 ? "start" : (idx === n - 1 && n > 8 ? "end" : "middle");
      return `<text class="adm-ai-axis-txt${idx === activeIdx ? " is-active" : ""}" x="${cx}" y="${H - 7}" text-anchor="${anchor}">${esc(b.label)}</text>`;
    }).join("");

    let bodySvg = "";
    if (chartType === "area" && modelList.length && n >= 2) {
      // Строим накопительные слои сверху вниз, чтобы верхние области не перекрывали нижние
      const cumMatrix = [];
      let prevCum = new Array(n).fill(0);
      modelList.forEach((m) => {
        const nextCum = buckets.map((b, i) => prevCum[i] + bucketValueFor(b, m.id));
        cumMatrix.push({ model: m, lower: prevCum.slice(), upper: nextCum });
        prevCum = nextCum;
      });
      const ptX = (i) => padL + ((i + 0.5) * slotW);
      const ptY = (val) => plotBottom - Math.min(1, Math.max(0, val / yMax)) * plotH;

      bodySvg = cumMatrix.slice().reverse().map((layer) => {
        const topPts = layer.upper.map((val, i) => ({ x: ptX(i), y: ptY(val) }));
        const botPts = layer.lower.slice().reverse().map((val, revI) => {
          const origI = n - 1 - revI;
          return { x: ptX(origI), y: ptY(val) };
        });
        const topD = monotonePath(topPts);
        const botD = monotonePath(botPts);
        const areaD = `${topD} L ${botPts[0].x.toFixed(2)} ${botPts[0].y.toFixed(2)} ${botD.replace(/^M\s+[-0-9.]+\s+[-0-9.]+/, "")} Z`;
        return `<path d="${areaD}" fill="${esc(layer.model.color)}" opacity="0.28"/>
          <path d="${topD}" fill="none" stroke="${esc(layer.model.color)}" stroke-width="2" stroke-linecap="round"/>`;
      }).join("");

      bodySvg += buckets.map((b, i) => {
        const cx = padL + i * slotW;
        const isAct = i === activeIdx;
        return `<g class="adm-ai-col-hit" data-a="adm-ai-bucket" data-idx="${i}" tabindex="0" role="button" aria-label="${esc(b.label)}">
          ${isAct ? `<line x1="${(cx + slotW / 2).toFixed(2)}" y1="${padT}" x2="${(cx + slotW / 2).toFixed(2)}" y2="${plotBottom}" stroke="var(--accent)" stroke-dasharray="3 3" stroke-width="1.4"/>` : ""}
          <rect x="${cx.toFixed(2)}" y="${padT}" width="${slotW.toFixed(2)}" height="${plotH}" fill="transparent"/>
        </g>`;
      }).join("");
    } else {
      const barW = Math.max(6, Math.min(28, slotW * 0.66));
      bodySvg = buckets.map((b, i) => {
        const cx = padL + (i + 0.5) * slotW;
        const bx = cx - barW / 2;
        const isAct = i === activeIdx;
        let curY = plotBottom;
        const rects = modelList.map((m) => {
          const val = bucketValueFor(b, m.id);
          if (val <= 0) return "";
          const segH = Math.max(1.5, (val / yMax) * plotH);
          curY -= segH;
          return `<rect x="${bx.toFixed(2)}" y="${Math.max(padT, curY).toFixed(2)}" width="${barW.toFixed(2)}" height="${segH.toFixed(2)}" rx="1.5" fill="${esc(m.color)}"/>`;
        }).join("");
        return `<g class="adm-ai-col-hit${isAct ? " is-active" : ""}" data-a="adm-ai-bucket" data-idx="${i}" tabindex="0" role="button" aria-label="${esc(b.label)}">
          ${isAct ? `<rect x="${(cx - slotW / 2).toFixed(2)}" y="${padT}" width="${slotW.toFixed(2)}" height="${plotH}" fill="var(--accent-soft)" rx="4"/>` : ""}
          ${rects}
          <rect x="${(cx - slotW / 2).toFixed(2)}" y="0" width="${slotW.toFixed(2)}" height="${H}" fill="transparent"/>
        </g>`;
      }).join("");
    }

    const inspectIdx = activeIdx >= 0 ? activeIdx : buckets.reduce((bestI, b, idx, arr) => (bucketTotal(b) >= bucketTotal(arr[bestI]) ? idx : bestI), 0);
    const inspBucket = buckets[inspectIdx];
    const inspItems = inspBucket && inspBucket.byModel
      ? modelList.filter((m) => bucketValueFor(inspBucket, m.id) > 0).map((m) => {
          const bm = inspBucket.byModel[m.id];
          const valStr = metric === "tokens"
            ? `${fmtCompactNum(bm.tokens)} ток.`
            : fmtMoney(bm.costUsd, bm.costRub, cur);
          return `<span class="adm-ai-tip-chip"><i style="background:${esc(m.color)}"></i>${esc(m.id)}: <b class="num">${esc(valStr)}</b></span>`;
        }).join("")
      : "";

    const legendHTML = renderChartLegendHTML(modelList, selectedModel);

    return `<div class="adm-ai-svg-wrap">
      <svg class="adm-ai-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Распределение расхода и токенов ИИ">
        ${gridSvg}
        <line class="adm-ai-base-line" x1="${padL}" y1="${plotBottom}" x2="${W - padR}" y2="${plotBottom}"/>
        ${bodySvg}
        ${xLabelsSvg}
      </svg>
    </div>
    ${legendHTML}
    ${inspBucket ? `<div class="adm-ai-bucket-tip small">
      <span class="muted">Срез <b style="color:var(--ink)">${esc(inspBucket.label)}</b> · вызовов: <b class="num" style="color:var(--ink)">${inspBucket.totalCalls || 0}</b> · всего: <b class="num" style="color:var(--ink)">${esc(metric === "tokens" ? fmtCompactNum(inspBucket.totalTokens) + " ток." : fmtMoney(inspBucket.totalCostUsd, inspBucket.totalCostRub, cur))}</b></span>
      ${inspItems ? `<div class="adm-ai-tip-chips">${inspItems}</div>` : `<span class="muted">Вызовов за интервал не было</span>`}
    </div>` : ""}`;
  }

  function renderMultiLineTrendSVG(ts, models, activeIdx, selectedModel) {
    const buckets = Array.isArray(ts && ts.buckets) ? ts.buckets : [];
    const modelList = Array.isArray(models) ? models.slice(0, 12) : [];
    if (!buckets.length) return `<div class="adm-empty"><b>Данных для тренда пока нет</b></div>`;

    const callVals = [];
    buckets.forEach((b) => {
      if (modelList.length) {
        modelList.forEach((m) => callVals.push(Number((b.byModel && b.byModel[m.id] && b.byModel[m.id].calls) || 0)));
      } else {
        callVals.push(Number(b.totalCalls) || 0);
      }
    });
    const yMax = niceAxisMax(Math.max(4, ...callVals));
    const W = 760;
    const H = 216;
    const padL = 48;
    const padR = 16;
    const padT = 18;
    const padB = 30;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const plotBottom = padT + plotH;
    const n = buckets.length;
    const denomX = Math.max(1, n - 1);

    const gridSvg = [0, 0.25, 0.5, 0.75, 1].map((f) => {
      const gy = (plotBottom - f * plotH).toFixed(1);
      return `<line class="adm-ai-grid-line" x1="${padL}" y1="${gy}" x2="${W - padR}" y2="${gy}"/>
        <text class="adm-ai-axis-txt" x="${padL - 8}" y="${Number(gy) + 3.5}" text-anchor="end">${esc(fmtAxisTick(yMax * f, "calls", "rub"))}</text>`;
    }).join("");

    const seriesToRender = modelList.length ? modelList : [{ id: "Все модели", color: "var(--accent)" }];
    const pathsSvg = seriesToRender.map((m) => {
      const pts = buckets.map((b, i) => {
        const val = modelList.length
          ? Number((b.byModel && b.byModel[m.id] && b.byModel[m.id].calls) || 0)
          : (Number(b.totalCalls) || 0);
        const x = padL + (n === 1 ? plotW / 2 : (i * plotW) / denomX);
        const y = plotBottom - Math.min(1, Math.max(0, val / yMax)) * plotH;
        return { x, y, val };
      });
      const d = monotonePath(pts);
      return `<path d="${d}" fill="none" stroke="${esc(m.color)}" stroke-width="${seriesToRender.length > 5 ? 1.8 : 2.3}" stroke-linecap="round" stroke-linejoin="round"/>`;
    }).join("");

    const xTicks = tickIndices(n, 8);
    const xLabelsSvg = xTicks.map((idx) => {
      const b = buckets[idx];
      if (!b) return "";
      const x = (padL + (n === 1 ? plotW / 2 : (idx * plotW) / denomX)).toFixed(2);
      const anchor = idx === 0 && n > 6 ? "start" : (idx === n - 1 && n > 6 ? "end" : "middle");
      return `<text class="adm-ai-axis-txt${idx === activeIdx ? " is-active" : ""}" x="${x}" y="${H - 7}" text-anchor="${anchor}">${esc(b.label)}</text>`;
    }).join("");

    const hitW = plotW / Math.max(1, n);
    const hitSvg = buckets.map((b, i) => {
      const xCenter = padL + (n === 1 ? plotW / 2 : (i * plotW) / denomX);
      return `<g data-a="adm-ai-bucket" data-idx="${i}" tabindex="0" role="button" aria-label="${esc(b.label)}">
        ${i === activeIdx ? `<line x1="${xCenter.toFixed(2)}" y1="${padT}" x2="${xCenter.toFixed(2)}" y2="${plotBottom}" stroke="var(--accent)" stroke-dasharray="3 3" stroke-width="1.3"/>` : ""}
        <rect x="${Math.max(padL, xCenter - hitW / 2).toFixed(2)}" y="${padT}" width="${hitW.toFixed(2)}" height="${plotH}" fill="transparent"/>
      </g>`;
    }).join("");

    const legendHTML = renderChartLegendHTML(modelList, selectedModel);

    return `<div class="adm-ai-svg-wrap">
      <svg class="adm-ai-svg" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Тренд вызовов моделей по времени">
        ${gridSvg}
        <line class="adm-ai-base-line" x1="${padL}" y1="${plotBottom}" x2="${W - padR}" y2="${plotBottom}"/>
        ${pathsSvg}
        ${hitSvg}
        ${xLabelsSvg}
      </svg>
    </div>${legendHTML}`;
  }

  function renderKeysSubtab(d, currency, fmtRub, state) {
    const sk = d.smartKeyCapacity || {};
    const gw = d.gateway || {};
    const tel = gw.telemetry || {};
    const slots = Array.isArray(sk.slots) ? sk.slots : [];
    const byModel = Array.isArray(sk.byModel) ? sk.byModel : [];
    const unused = Array.isArray(sk.unusedKeys) ? sk.unusedKeys : [];
    const poolSum = sk.poolSummary || {};
    const vault = ensureVaultState(state);
    const curPool = POOL_META[vault.pool] ? vault.pool : "paid";
    const poolFilter = (vault.poolFilter && POOL_META[vault.poolFilter]) ? vault.poolFilter : "all";

    const lastRes = vault.lastResult;
    const resultBannerHTML = lastRes
      ? `<div class="adm-ai-vault-result">
          <span><b>Готово (${esc(POOL_META[curPool].label)}):</b> добавлено <b>${Number(lastRes.added) || 0}</b>${lastRes.trashedOnAdd ? `, нерабочих сразу в свалку: <b>${Number(lastRes.trashedOnAdd)}</b>` : ""}${lastRes.duplicates ? `, дубликатов пропущено: ${Number(lastRes.duplicates)}` : ""}.</span>
        </div>`
      : "";

    const placeholderMap = {
      free: "AIzaSy...\nsk-or-v1-...   # OpenRouter :free\nOPENROUTER_API_KEY=sk-or-v1-... | gemma-4-31b-it",
      paid: "sk-proj-... | gpt-6-astra\nhttps://api.deepseek.com | sk-...\nOPENAI_API_KEY=sk-...",
      decision: "AIzaSyKey1\nAIzaSyKey2\nGEMINI_API_KEYS=AIzaSyKey3,AIzaSyKey4"
    };

    const vaultFormHTML = `<div class="adm-section-card adm-ai-vault-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div>
          <h2 class="h3" style="margin:0">Умное добавление API-ключей</h2>
          <div class="small muted" style="margin-top:3px">Автоматически распознаёт провайдера и модели из любого формата; исчерпанные ключи (402 / 401 / лимит 429) сразу уходят в свалку.</div>
        </div>
        <div class="adm-ai-seg" role="group" aria-label="Пул назначения">
          ${POOL_ORDER.map((pKey) => {
            const ps = poolSum[pKey] || {};
            const total = ps.total != null ? Number(ps.total) : slots.filter((s) => (s.pool || "paid") === pKey).length;
            const usable = ps.usable != null ? Number(ps.usable) : slots.filter((s) => (s.pool || "paid") === pKey && s.available).length;
            return `<button type="button" class="adm-ai-seg-btn" data-a="adm-ai-vault-pool" data-v="${pKey}" aria-pressed="${curPool === pKey ? "true" : "false"}">${esc(POOL_META[pKey].label)} <span class="num muted" style="font-weight:500;margin-left:3px">${usable}/${total}</span></button>`;
          }).join("")}
        </div>
      </div>
      <form class="adm-ai-vault-form" data-f="adm-ai-keys-add">
        <div class="field">
          <label for="adm-ai-key-raw-inp">Вставьте ключи для пула «${esc(POOL_META[curPool].label)}»</label>
          <textarea id="adm-ai-key-raw-inp" class="input adm-ai-vault-textarea" name="rawText" data-adm-input="ai-key-raw" rows="4" placeholder="${esc(placeholderMap[curPool])}">${esc(vault.rawText || "")}</textarea>
        </div>
        <div id="adm-ai-vault-live-preview" class="adm-ai-preview-line">${renderLivePreviewHTML(vault.rawText, curPool, vault.preview)}</div>
        <div class="adm-ai-vault-opts">
          <div class="field">
            <label for="adm-ai-key-base-inp">Base URL (опционально)</label>
            <input id="adm-ai-key-base-inp" class="input" type="text" name="baseUrl" data-adm-input="ai-key-base" value="${esc(vault.baseUrl || "")}" placeholder="Например https://api.openai.com/v1">
          </div>
          <div class="field">
            <label for="adm-ai-key-models-inp">Модели через запятую (опционально)</label>
            <input id="adm-ai-key-models-inp" class="input" type="text" name="models" data-adm-input="ai-key-models" value="${esc(vault.models || "")}" placeholder="${curPool === "decision" ? "gemini-3.1-flash-lite" : "gpt-6-astra, claude-sonnet-5-5"}">
          </div>
          <div class="field">
            <label for="adm-ai-key-label-inp">Метка (опционально)</label>
            <input id="adm-ai-key-label-inp" class="input" type="text" name="label" data-adm-input="ai-key-label" value="${esc(vault.label || "")}" placeholder="Например Аккаунт #2">
          </div>
        </div>
        <div class="adm-ai-vault-foot">
          <label class="adm-ai-check">
            <input type="checkbox" name="probe" data-adm-change="ai-key-probe" data-id="probe"${vault.probe !== false ? " checked" : ""}>
            <span>Проверить ключи сразу (нерабочие сразу в свалку)</span>
          </label>
          <div class="row" style="gap:8px;flex-wrap:wrap">
            <button type="button" class="btn ghost sm" data-a="adm-ai-key-preview"${vault.busy ? " disabled" : ""}>Разобрать превью</button>
            <button type="submit" class="btn sm"${vault.busy ? " disabled" : ""}>${vault.busy ? "Проверка и сохранение…" : `+ Добавить в «${esc(POOL_META[curPool].shortLabel)}»`}</button>
          </div>
        </div>
      </form>
      ${resultBannerHTML}
    </div>`;

    const summaryBanner = `<div class="adm-section-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap">
        <div>
          <h2 class="h3" style="margin:0">Умная доступность API и ключей: <span class="num">${sk.availableKeys || 0} / ${sk.totalKeys || 0}</span></h2>
          <div class="small muted" style="margin-top:4px">${esc(sk.summaryNote || "")}</div>
        </div>
        ${confidenceBadge(sk.runwayConfidence)}
      </div>
      <div class="adm-ops-grid" style="margin-top:6px">
        <div class="adm-ops-card">
          <b>Состояние пула (${sk.totalKeys || 0} ключей)</b>
          <div class="adm-kv-list">
            <div class="adm-kv-row"><span class="adm-kv-key">Доступны сейчас</span><span class="adm-kv-val num">${sk.availableKeys || 0} (${sk.availabilityPct || 0}%)</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Эффективная мощность</span><span class="adm-kv-val num">${Number(sk.effectiveAvailableKeys || 0).toFixed(2)} (${sk.effectiveAvailabilityPct || 0}%)</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Cooldown 429 / В свалке</span><span class="adm-kv-val num">${sk.cooldownKeys || 0} / ${unused.length}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Давление 429 по пулу</span><span class="adm-kv-val num">${sk.rateLimitPressurePct || 0}%</span></div>
          </div>
        </div>
        <div class="adm-ops-card">
          <b>Оценка оставшихся квот</b>
          <div class="adm-kv-list">
            <div class="adm-kv-row"><span class="adm-kv-key">Ключи с точным балансом (${sk.knownQuotaKeysCount || 0})</span><span class="adm-kv-val num">${esc(fmtMoney(sk.knownRemainingUsd, (sk.knownRemainingUsd || 0) * (d.usdRubRate || 95), currency))}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Оценка скрытых по аналогам (${sk.estimatedQuotaKeysCount || 0})</span><span class="adm-kv-val num">${esc(fmtMoney(sk.estimatedUnknownRemainingUsd, (sk.estimatedUnknownRemainingUsd || 0) * (d.usdRubRate || 95), currency))}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Скрытая квота без аналогов</span><span class="adm-kv-val num">${sk.unknownQuotaKeysCount || 0} кл.</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Запас хода (оценка)</span><span class="adm-kv-val num">${sk.estimatedTotalRunwayDays != null ? `~${sk.estimatedTotalRunwayDays} дн.` : "по здоровью 429"}</span></div>
          </div>
        </div>
        <div class="adm-ops-card">
          <b>Телеметрия LLM-шлюза и New-API</b>
          <div class="adm-kv-list">
            <div class="adm-kv-row"><span class="adm-kv-key">New-API шлюз</span><span class="adm-kv-val">${gw.enabled ? (gw.newApiOk ? "Активен ✓" : "Настроен (нет связи)") : "Выкл / Прямые ключи"}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Ретраи той же модели</span><span class="adm-kv-val num">${Number(tel.sameModelRetries) || 0}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">Склейки стрима</span><span class="adm-kv-val num">${Number(tel.streamContinuations) || 0}</span></div>
            <div class="adm-kv-row"><span class="adm-kv-key">429 / 5xx ответы шлюза</span><span class="adm-kv-val num">${Number(tel.rateLimitedCount) || 0} / ${Number(tel.upstreamErrors) || 0}</span></div>
          </div>
        </div>
      </div>
    </div>`;

    const matrixHTML = byModel.length
      ? `<div class="adm-section-card">
          <div class="row between"><h2 class="h3" style="margin:0">Доступность API по моделям</h2><span class="small muted">Моделей: ${byModel.length}</span></div>
          <div class="adm-ai-model-matrix">
            ${byModel.map((m) => `<div class="adm-ai-matrix-card${m.lowStock ? " is-low" : ""}">
              <div class="row between" style="gap:8px">
                <b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(m.model)}</b>
                <span class="adm-ai-badge ${m.availableKeys > 0 ? (m.lowStock ? "is-warn" : "is-good") : "is-bad"} num">${m.availableKeys}/${m.totalKeys}</span>
              </div>
              <div class="small muted num" style="margin-top:6px">Эфф. мощность: ${Number(m.effectiveAvailable || 0).toFixed(1)} · скрытых квот: ${m.unknownQuotaKeys || 0}</div>
              ${(m.knownRemainingUsd > 0 || m.estimatedRemainingUsd > 0) ? `<div class="small num" style="margin-top:2px">Остаток: ~${esc(fmtMoney((m.knownRemainingUsd || 0) + (m.estimatedRemainingUsd || 0), ((m.knownRemainingUsd || 0) + (m.estimatedRemainingUsd || 0)) * (d.usdRubRate || 95), currency))}</div>` : ""}
            </div>`).join("")}
          </div>
        </div>`
      : "";

    const filteredSlots = poolFilter === "all"
      ? slots
      : slots.filter((s) => (s.pool || "paid") === poolFilter);

    const filterPillsHTML = `<div class="adm-filter-pills" role="group" aria-label="Фильтр пула">
      <button type="button" class="adm-filter-btn" data-a="adm-ai-pool-filter" data-v="all" aria-pressed="${poolFilter === "all" ? "true" : "false"}">Все (${slots.length})</button>
      ${POOL_ORDER.map((pKey) => {
        const cnt = slots.filter((s) => (s.pool || "paid") === pKey).length;
        return `<button type="button" class="adm-filter-btn" data-a="adm-ai-pool-filter" data-v="${pKey}" aria-pressed="${poolFilter === pKey ? "true" : "false"}">${esc(POOL_META[pKey].shortLabel)} (${cnt})</button>`;
      }).join("")}
    </div>`;

    const keysTableHTML = `<div class="adm-section-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div>
          <h2 class="h3" style="margin:0">Реестр ключей и каналов оркестратора</h2>
          <div class="small muted">Секреты ключей зашифрованы в PostgreSQL · показывается только маска</div>
        </div>
        ${filterPillsHTML}
      </div>
      ${filteredSlots.length
        ? `<div class="adm-table-wrap">
            <table class="adm-users-table">
              <thead>
                <tr>
                  <th>Канал / Ключ</th>
                  <th>Пул</th>
                  <th>Модели</th>
                  <th>Состояние</th>
                  <th>Режим квоты</th>
                  <th>Остаток / Использовано</th>
                  <th>Здоровье</th>
                  <th>Анализ алгоритма</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                ${filteredSlots.map((s) => {
                  const usdRate = Number(d.usdRubRate) || 95;
                  const remVal = s.knownBalanceUsd != null
                    ? fmtMoney(s.knownBalanceUsd, s.knownBalanceUsd * usdRate, currency)
                    : (s.estimatedRemainingUsd != null ? "~" + fmtMoney(s.estimatedRemainingUsd, s.estimatedRemainingUsd * usdRate, currency) : "Неизвестно");
                  const usedStr = fmtMoney(s.usedQuotaUsd, (s.usedQuotaUsd || 0) * usdRate, currency);
                  const hp = Math.max(0, Math.min(100, Number(s.healthScore) || 0));
                  const barCls = hp >= 65 ? "is-good" : (hp >= 25 ? "is-warn" : "is-bad");
                  const modelsArr = Array.isArray(s.models) ? s.models : [];
                  const actionsCell = s.canManage && s.vaultId
                    ? `<div class="adm-ai-row-actions">
                        <button type="button" class="btn ghost sm" data-a="adm-ai-key-probe" data-id="${esc(s.vaultId)}">Проверить</button>
                        <button type="button" class="btn ghost sm" data-a="adm-ai-key-trash" data-id="${esc(s.vaultId)}">В свалку</button>
                      </div>`
                    : `<span class="small muted">Конфиг</span>`;
                  return `<tr>
                    <td class="adm-cell-primary" data-label="Канал / Ключ"><b>${esc(s.name)}</b><div class="small muted">${esc(s.sourceLabel || s.source)} · ${esc(s.providerLabel || s.provider || "—")}${s.keyMasked ? ` · <code>${esc(s.keyMasked)}</code>` : ""}</div></td>
                    <td data-label="Пул">${poolBadge(s.pool, s.poolLabel)}</td>
                    <td class="adm-cell-block" data-label="Модели">${modelsArr.length
                      ? `<div class="adm-ai-tags">${modelsArr.slice(0, 6).map((m) => `<span class="adm-ai-tag">${esc(m)}</span>`).join("")}${modelsArr.length > 6 ? `<span class="adm-ai-tag">+${modelsArr.length - 6}</span>` : ""}</div>`
                      : `<span class="small muted">Любая модель пула</span>`}</td>
                    <td data-label="Состояние">${keyStateBadge(s.state)}</td>
                    <td data-label="Режим квоты">${quotaModeBadge(s.quotaMode)}</td>
                    <td class="num" data-label="Остаток / Использовано"><b>${esc(remVal)}</b><div class="small muted">Потрачено: ${esc(usedStr)}</div></td>
                    <td data-label="Здоровье">
                      <div class="adm-ai-health-cell">
                        <div class="adm-ai-meter"><i class="${barCls}" style="width:${hp}%"></i></div>
                        <span class="small num">${hp}%</span>
                      </div>
                      <div class="small muted num">${s.responseTimeMs ? Math.round(s.responseTimeMs) + " мс" : "—"} · 429: ${s.rateLimited || 0}</div>
                    </td>
                    <td class="adm-cell-block" data-label="Анализ алгоритма"><span class="small">${esc(s.explanation || "—")}</span></td>
                    <td class="adm-col-actions" data-label="Действия">${actionsCell}</td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>`
        : `<div class="adm-empty"><b>Активные каналы и ключи не обнаружены</b><p class="small muted">Вставьте ключи в форму выше для нужного пула или подключите New-API в .env.</p></div>`}
    </div>`;

    const hasDeletableTrash = unused.some((u) => u && u.canDelete);
    const trashHTML = `<div class="adm-section-card adm-ai-trash-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div class="row" style="gap:8px;align-items:center;flex-wrap:wrap">
          <h2 class="h3" style="margin:0">Неиспользуемые ключи (Свалка)</h2>
          <span class="adm-ai-badge ${unused.length > 0 ? "is-bad" : "is-muted"} num">${unused.length}</span>
        </div>
        ${hasDeletableTrash ? `<button type="button" class="btn ghost sm" data-a="adm-ai-key-clear-trash">Очистить свалку</button>` : ""}
      </div>
      ${unused.length
        ? `<div class="adm-table-wrap">
            <table class="adm-users-table">
              <thead>
                <tr>
                  <th>Ключ / Источник</th>
                  <th>Пул</th>
                  <th>Причина отправки на свалку</th>
                  <th>Запросы</th>
                  <th>Дата</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                ${unused.map((u) => {
                  const canManage = u.vaultId && (u.canRestore || u.canDelete);
                  const acts = canManage
                    ? `<div class="adm-ai-row-actions">
                        ${u.canRestore ? `<button type="button" class="btn ghost sm" data-a="adm-ai-key-restore" data-id="${esc(u.vaultId)}">Восстановить</button>` : ""}
                        ${u.canDelete ? `<button type="button" class="btn ghost sm" data-a="adm-ai-key-delete" data-id="${esc(u.vaultId)}">Удалить</button>` : ""}
                      </div>`
                    : `<span class="small muted">Конфиг .env / New-API</span>`;
                  return `<tr>
                    <td class="adm-cell-primary" data-label="Ключ / Источник"><b>${esc(u.keyMasked || u.label || u.id)}</b><div class="small muted">${esc(u.label || u.providerLabel || "—")}${u.sourceLabel ? ` · ${esc(u.sourceLabel)}` : ""}</div></td>
                    <td data-label="Пул">${poolBadge(u.pool, u.poolLabel)}</td>
                    <td class="adm-cell-block" data-label="Причина"><span class="small" style="color:var(--bad)">${esc(u.reason || "Квота исчерпана")}</span></td>
                    <td class="num" data-label="Запросы"><span class="small">${Number(u.requests || 0)} (усп. ${Number(u.successCount || 0)})</span></td>
                    <td class="small muted num" data-label="Дата">${esc(formatDateTimeShort(u.trashedAt))}</td>
                    <td class="adm-col-actions" data-label="Действия">${acts}</td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>`
        : `<div class="small muted">Свалка пуста. Когда у ключа заканчивается баланс (402), падает авторизация (401/403) или исчерпывается квота (429), он автоматически снимается с ротации и попадает в этот список.</div>`}
    </div>`;

    return `${vaultFormHTML}${summaryBanner}${matrixHTML}${keysTableHTML}${trashHTML}`;
  }

  function renderUsersSubtab(d, currency) {
    const rows = Array.isArray(d.userAnalytics) ? d.userAnalytics : [];
    const db = d.dailyBurn || {};
    if (!rows.length) {
      return `<div class="adm-empty"><b>Расхода ИИ по пользователям за выбранный период ещё нет</b></div>`;
    }
    return `<div class="adm-section-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div>
          <h2 class="h3" style="margin:0">Расход оркестратора по пользователям</h2>
          <div class="small muted">Среднее за ${db.spanDays || 1} дн. · сопоставление с оплаченным тарифом (маржа)</div>
        </div>
        <span class="small muted num">Пользователей: ${rows.length}</span>
      </div>
      <div class="adm-table-wrap">
        <table class="adm-users-table">
          <thead>
            <tr>
              <th>Пользователь</th>
              <th>Тариф ИИ</th>
              <th>Баланс (5ч / 7д)</th>
              <th>Вызовы</th>
              <th>Токены</th>
              <th>Расход ИИ</th>
              <th>В день</th>
              <th>Маржа (тариф − ИИ)</th>
              <th>Топ модель</th>
              <th>Последний вызов</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map((u) => {
              const margin = Number(u.marginRub) || 0;
              const marginUsd = margin / (Number(d.usdRubRate) || 95);
              const marginCls = margin > 0 ? "is-good" : (margin < 0 ? "is-bad" : "is-muted");
              const q = u.quota || null;
              let balHTML = `<span class="small muted">—</span>`;
              if (q) {
                const lim5 = Number(q.limit5hRub) || 0;
                const lim7 = Number(q.limit7dRub) || 0;
                const has5 = Boolean(q.has5hLimit) && lim5 > 0;
                if (!has5 && lim7 <= 0) {
                  balHTML = `<span class="small muted">Безлимит</span>`;
                } else {
                  const pctStyle = (pct) => (pct <= 0 ? ' style="color:var(--bad);font-weight:700"' : (pct <= 15 ? ' style="color:var(--warn, #d97706);font-weight:700"' : ""));
                  const p5 = q.remaining5hPct != null ? Number(q.remaining5hPct) : 100;
                  const p7 = q.remaining7dPct != null ? Number(q.remaining7dPct) : 100;
                  const l5 = has5 ? `<div class="small num"${pctStyle(p5)}>5ч: ${esc(formatRubVal(q.used5hRub))} / ${esc(formatRubVal(lim5))} ₽ (${p5}%)</div>` : "";
                  const l7 = lim7 > 0 ? `<div class="small muted num"${pctStyle(p7)}>7д: ${esc(formatRubVal(q.used7dRub))} / ${esc(formatRubVal(lim7))} ₽ (${p7}%)</div>` : "";
                  balHTML = `<div class="stack" style="gap:2px">${l5}${l7}</div>`;
                }
              }
              return `<tr>
                <td class="adm-cell-primary" data-label="Пользователь">
                  <b>${esc(u.displayName || u.ownerId)}</b>
                  <div class="small muted">${esc(u.phone || (u.username ? "@" + u.username : u.ownerId))}</div>
                </td>
                <td data-label="Тариф ИИ"><span class="adm-plan-pill is-${esc(u.planId || "free")}">${esc(u.planName || "Бесплатный")}</span>${u.planPriceRub ? `<div class="small muted num">${Number(u.planPriceRub).toLocaleString("ru-RU")} ₽</div>` : ""}</td>
                <td data-label="Баланс (5ч / 7д)">${balHTML}</td>
                <td class="num" data-label="Вызовы"><b>${Number(u.calls || 0).toLocaleString("ru-RU")}</b></td>
                <td class="num" data-label="Токены"><b>${esc(fmtCompactNum(u.totalTokens))}</b><div class="small muted">кэш ${u.cacheHitPct || 0}%</div></td>
                <td class="num" data-label="Расход ИИ"><b>${esc(fmtMoney(u.costUsd, u.costRub, currency))}</b></td>
                <td class="num" data-label="В день">${esc(fmtMoney((Number(u.avgDailyCostRub) || 0) / (Number(d.usdRubRate) || 95), u.avgDailyCostRub, currency))}/д</td>
                <td class="num" data-label="Маржа (тариф − ИИ)"><span class="adm-ai-badge ${marginCls}">${margin > 0 ? "+" : ""}${esc(fmtMoney(marginUsd, margin, currency))}</span></td>
                <td data-label="Топ модель"><code>${esc(u.topModel || "—")}</code></td>
                <td class="small muted num" data-label="Последний вызов">${esc(formatDateTimeShort(u.lastActiveAt))}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>`;
  }

  function ensurePlanLimitDrafts(state) {
    if (!state.drafts) state.drafts = {};
    if (!state.drafts.planLimits) state.drafts.planLimits = {};
    return state.drafts.planLimits;
  }

  function getPlanLimitServerRow(state, planId) {
    const items = (state && state.data && state.data.aiAnalytics && Array.isArray(state.data.aiAnalytics.planLimits))
      ? state.data.aiAnalytics.planLimits
      : [];
    return items.find((it) => it && it.planId === planId) || null;
  }

  function formatMillions(tokens) {
    const tok = Math.max(0, Math.round(Number(tokens) || 0));
    if (tok <= 0) return "0M";
    const m = Math.round((tok / 1e6) * 100) / 100;
    return `${m}M`;
  }

  function fmtQuotaCap(tokens) {
    const t = Math.max(0, Math.round(Number(tokens) || 0));
    return t >= 1e6 ? formatMillions(t) : fmtCompactNum(t);
  }

  function formatRubVal(v) {
    const num = Math.max(0, Math.round((Number(v) || 0) * 10000) / 10000);
    const s = Number.isInteger(num) ? String(num) : String(num).replace(/(\.\d*?[1-9])0+$/, "$1").replace(/\.0+$/, "");
    const parts = s.split(".");
    parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, " ");
    return parts.length > 1 ? `${parts[0]}.${parts[1]}` : parts[0];
  }

  function formatRubInput(v) {
    const num = Math.max(0, Math.round((Number(v) || 0) * 10000) / 10000);
    return Number.isInteger(num) ? String(num) : String(num).replace(/(\.\d*?[1-9])0+$/, "$1").replace(/\.0+$/, "");
  }

  function parseRubInput(rawVal, maxVal, allowEmptyZero) {
    const cleaned = String(rawVal == null ? "" : rawVal).trim().replace(",", ".");
    if (!cleaned) return allowEmptyZero ? 0 : NaN;
    const val = Number(cleaned);
    const cap = Number.isFinite(Number(maxVal)) ? Number(maxVal) : 10_000_000;
    if (!Number.isFinite(val) || val < 0 || val > cap) return NaN;
    return Math.round(val * 10000) / 10000;
  }

  function blendedRubPer1M(inRub, crRub, outRub) {
    const inR = Math.max(0, Number(inRub) || 0);
    const crR = Math.max(0, Number(crRub) || 0);
    const outR = Math.max(0, Number(outRub) || 0);
    const mix = 0.8 * inR + 0.2 * outR;
    if (mix > 0) return mix;
    return crR > 0 ? crR : Math.max(inR, outR);
  }

  function buildMergedPlanLimitRow(item, draftsMap) {
    const d = (draftsMap && item && draftsMap[item.planId]) || null;
    return {
      planId: item.planId,
      has5hLimit: d && d.has5hLimit !== undefined ? !!d.has5hLimit : !!item.has5hLimit,
      limit5hRub: d && d.limit5hRub !== undefined ? d.limit5hRub : formatRubInput(item.limit5hRub),
      limit7dRub: d && d.limit7dRub !== undefined ? d.limit7dRub : formatRubInput(item.limit7dRub),
    };
  }

  function isPlanLimitDirty(item, cur) {
    if (!item || !cur) return false;
    const r5 = parseRubInput(cur.limit5hRub, 1_000_000, true);
    const r7 = parseRubInput(cur.limit7dRub, 10_000_000, true);
    const srv5 = Math.round((Number(item.limit5hRub) || 0) * 100) / 100;
    const srv7 = Math.round((Number(item.limit7dRub) || 0) * 100) / 100;
    return (
      Boolean(cur.has5hLimit) !== Boolean(item.has5hLimit)
      || !Number.isFinite(r5)
      || Math.abs(Math.round(r5 * 100) / 100 - srv5) > 1e-6
      || !Number.isFinite(r7)
      || Math.abs(Math.round(r7 * 100) / 100 - srv7) > 1e-6
    );
  }

  function formatLimitRubHint(rubVal, enabled, opusBlended) {
    if (!enabled) return "Без 5ч лимита";
    const rub = parseRubInput(rubVal, 10_000_000, true);
    if (!Number.isFinite(rub) || rub <= 0) return "Без лимита (0 ₽)";
    const rate = Number.isFinite(Number(opusBlended)) && Number(opusBlended) > 0 ? Number(opusBlended) : 684;
    const opusTok = Math.round((rub / rate) * 1_000_000);
    return `${formatRubVal(rub)} ₽ (≈ ${fmtQuotaCap(opusTok)} смеш. Opus 5.5)`;
  }

  function safeModelDomId(modelId) {
    return String(modelId == null ? "" : modelId).replace(/[^a-z0-9_-]+/gi, "_");
  }

  function ensureModelPriceDrafts(state) {
    if (!state.drafts) state.drafts = {};
    if (!state.drafts.modelPrices) state.drafts.modelPrices = {};
    return state.drafts.modelPrices;
  }

  function getModelPriceServerRow(state, modelId) {
    const items = (state && state.data && state.data.aiAnalytics && Array.isArray(state.data.aiAnalytics.modelPrices))
      ? state.data.aiAnalytics.modelPrices
      : [];
    return items.find((it) => it && it.modelId === modelId) || null;
  }

  function buildMergedModelPriceRow(item, draftsMap) {
    const d = (draftsMap && item && draftsMap[item.modelId]) || null;
    return {
      modelId: item.modelId,
      inputRub: d && d.inputRub !== undefined ? d.inputRub : formatRubInput(item.inputRub),
      cacheReadRub: d && d.cacheReadRub !== undefined ? d.cacheReadRub : formatRubInput(item.cacheReadRub),
      outputRub: d && d.outputRub !== undefined ? d.outputRub : formatRubInput(item.outputRub),
    };
  }

  function isModelPriceDirty(item, cur) {
    if (!item || !cur) return false;
    const inR = parseRubInput(cur.inputRub, 100_000, false);
    const crR = parseRubInput(cur.cacheReadRub, 100_000, false);
    const outR = parseRubInput(cur.outputRub, 500_000, false);
    if (![inR, crR, outR].every((n) => Number.isFinite(n))) return true;
    const sIn = Math.round((Number(item.inputRub) || 0) * 10000) / 10000;
    const sCr = Math.round((Number(item.cacheReadRub) || 0) * 10000) / 10000;
    const sOut = Math.round((Number(item.outputRub) || 0) * 10000) / 10000;
    return Math.abs(inR - sIn) > 1e-6 || Math.abs(crR - sCr) > 1e-6 || Math.abs(outR - sOut) > 1e-6;
  }

  function getProLimitsContext(state) {
    const d = (state && state.data && state.data.aiAnalytics) || null;
    const planItems = Array.isArray(d && d.planLimits) ? d.planLimits : [];
    const draftsMap = (state && state.drafts && state.drafts.planLimits) || {};
    const proItem = planItems.find((it) => it && it.planId === "pro") || null;
    let proLimit5hRub = 400;
    let proLimit7dRub = 2300;
    if (proItem) {
      const merged = buildMergedPlanLimitRow(proItem, draftsMap);
      const r5 = parseRubInput(merged.limit5hRub, 1_000_000, true);
      const r7 = parseRubInput(merged.limit7dRub, 10_000_000, true);
      proLimit5hRub = merged.has5hLimit && Number.isFinite(r5) ? r5 : 0;
      proLimit7dRub = Number.isFinite(r7) ? r7 : 0;
    }
    const priceItems = Array.isArray(d && d.modelPrices) ? d.modelPrices : [];
    const mpDrafts = (state && state.drafts && state.drafts.modelPrices) || {};
    const opusRow = priceItems.find((it) => it && it.modelId === "claude-opus-5-5") || null;
    let opusBlended = 684;
    if (opusRow) {
      const mergedOp = buildMergedModelPriceRow(opusRow, mpDrafts);
      const inR = parseRubInput(mergedOp.inputRub, 100_000, false);
      const crR = parseRubInput(mergedOp.cacheReadRub, 100_000, false);
      const outR = parseRubInput(mergedOp.outputRub, 500_000, false);
      if (Number.isFinite(inR) && Number.isFinite(crR) && Number.isFinite(outR)) {
        const b = blendedRubPer1M(inR, crR, outR);
        if (b > 0) opusBlended = b;
      }
    }
    return { proLimit5hRub, proLimit7dRub, opusBlended };
  }

  function formatProCapacityHint(inVal, crVal, outVal, proLimit5hRub, proLimit7dRub) {
    const inR = parseRubInput(inVal, 100_000, false);
    const crR = parseRubInput(crVal, 100_000, false);
    const outR = parseRubInput(outVal, 500_000, false);
    if (![inR, crR, outR].every((n) => Number.isFinite(n))) return "Укажите цены ≥ 0";
    if (inR <= 0 && crR <= 0 && outR <= 0) return "Безлимит (0 ₽ · не тратит баланс)";
    const blended = blendedRubPer1M(inR, crR, outR);
    if (blended <= 0) return "Безлимит (0 ₽)";
    const cap7 = proLimit7dRub > 0 ? Math.round((proLimit7dRub / blended) * 1_000_000) : 0;
    const cap5 = proLimit5hRub > 0 ? Math.round((proLimit5hRub / blended) * 1_000_000) : 0;
    const p7 = cap7 > 0 ? `${fmtQuotaCap(cap7)} / 7д` : "без 7д";
    const p5 = cap5 > 0 ? ` · ${fmtQuotaCap(cap5)} / 5ч` : "";
    return `${p7}${p5}`;
  }

  function renderLimitsSubtab(d, state) {
    const items = Array.isArray(d && d.planLimits) ? d.planLimits : [];
    const draftsMap = ensurePlanLimitDrafts(state);
    const anyCustom = items.some((it) => Boolean(it && it.isCustom));
    const priceItems = Array.isArray(d && d.modelPrices) ? d.modelPrices : [];
    const mpDrafts = ensureModelPriceDrafts(state);
    const anyCustomPrice = priceItems.some((it) => Boolean(it && it.isCustom));
    const usdRubRate = Number((d && d.usdRubRate) || 95);
    const { proLimit5hRub, proLimit7dRub, opusBlended } = getProLimitsContext(state);
    const opusSrv = priceItems.find((it) => it && it.modelId === "claude-opus-5-5") || null;
    const opusMerged = opusSrv ? buildMergedModelPriceRow(opusSrv, mpDrafts) : null;
    const opusInNum = opusMerged ? parseRubInput(opusMerged.inputRub, 100_000, false) : NaN;
    const opusCrNum = opusMerged ? parseRubInput(opusMerged.cacheReadRub, 100_000, false) : NaN;
    const opusOutNum = opusMerged ? parseRubInput(opusMerged.outputRub, 500_000, false) : NaN;
    const opusInDisp = formatRubVal(Number.isFinite(opusInNum) ? opusInNum : 380);
    const opusCrDisp = formatRubVal(Number.isFinite(opusCrNum) ? opusCrNum : 19);
    const opusOutDisp = formatRubVal(Number.isFinite(opusOutNum) ? opusOutNum : 1900);

    const headerCard = `<div class="adm-section-card adm-lim-head-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap;align-items:flex-start">
        <div class="stack" style="gap:6px;flex:1 1 440px">
          <h2 class="h3" style="margin:0">Внутренний бюджет тарифов и прайс API</h2>
          <div class="small muted">Бюджет задаётся во внутренней валюте (₽) на основе единого прайса API (курс ${esc(formatRubVal(usdRubRate))} ₽/$). Конечные пользователи видят только проценты остатка и таймер сброса — внутренний баланс полностью скрыт.</div>
        </div>
        <button type="button" class="btn ghost sm" data-a="adm-ai-plan-limit-reset-all"${anyCustom ? "" : " disabled"}>Сбросить все бюджеты</button>
      </div>
      <div class="adm-lim-formula">
        <div><b>Формула расхода:</b> <span class="num">расход ₽ = ((input + cacheWrite) × вход + cacheRead × кэш + output × выход) / 1M</span></div>
        <div class="small muted" id="adm-lim-opus-formula">Эталон: Claude Opus 5.5 (${esc(opusInDisp)} / ${esc(opusCrDisp)} / ${esc(opusOutDisp)} ₽ за 1M) · расход в квотах на 100% сходится с аналитикой «По пользователям».</div>
      </div>
    </div>`;

    if (!items.length) {
      return `${headerCard}<div class="adm-empty"><b>Список тарифов пуст</b><span>Нажмите «Обновить», чтобы загрузить конфигурацию лимитов.</span></div>`;
    }

    const tableCard = `<div class="adm-table-card">
      <div class="adm-table-wrap">
        <table class="adm-users-table adm-limits-table">
          <thead>
            <tr>
              <th>Тариф</th>
              <th>5ч окно</th>
              <th>Бюджет / 5 ч (₽)</th>
              <th>Бюджет / 7 дн (₽)</th>
              <th class="adm-col-actions">Действия</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((it) => {
              const pid = it.planId;
              const cur = buildMergedPlanLimitRow(it, draftsMap);
              const dirty = isPlanLimitDirty(it, cur);
              const rub5Hint = formatLimitRubHint(cur.limit5hRub, cur.has5hLimit, opusBlended);
              const rub7Hint = formatLimitRubHint(cur.limit7dRub, true, opusBlended);
              const def = it.defaults || {};
              const recLine = Number(def.limit7dRub || 0) === 0
                ? "Только GigaChat 3 · безлимит"
                : `реком.: ${formatRubVal(def.limit7dRub || 0)} ₽/7д`;
              return `<tr>
                <td class="adm-cell-primary" data-label="Тариф">
                  <div class="adm-lim-plan-cell">
                    <div class="adm-plan-head">
                      <span class="adm-plan-pill is-${esc(pid)}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(it.name)}</span>
                      <span class="adm-id-inline num">${esc(it.quotaMultiplier || "1×")}</span>
                      ${it.isCustom ? `<span class="adm-lim-custom-pill">Изменён</span>` : ""}
                    </div>
                    <div class="small muted num">${esc(it.priceFormatted || "0 ₽")} · ${esc(recLine)}</div>
                  </div>
                </td>
                <td data-label="5ч окно">
                  <label class="adm-lim-check" title="Включить скользящее 5-часовое окно">
                    <input type="checkbox" data-adm-change="ai-plan-limit-has5h" data-id="${esc(pid)}"${cur.has5hLimit ? " checked" : ""}>
                    <span>${cur.has5hLimit ? "Вкл." : "Выкл."}</span>
                  </label>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Бюджет / 5 ч (₽)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap">
                      <input type="number" min="0" max="1000000" step="any" class="adm-lim-inp has-unit num" data-adm-input="ai-plan-limit-rub5" data-id="${esc(pid)}" value="${esc(cur.limit5hRub)}"${cur.has5hLimit ? "" : " disabled"} aria-label="Бюджет за 5 часов в рублях для ${esc(it.name)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-lim-hint-rub5-${esc(pid)}">${esc(rub5Hint)}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Бюджет / 7 дн (₽)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap">
                      <input type="number" min="0" max="10000000" step="any" class="adm-lim-inp has-unit num" data-adm-input="ai-plan-limit-rub7" data-id="${esc(pid)}" value="${esc(cur.limit7dRub)}" aria-label="Бюджет за 7 дней в рублях для ${esc(it.name)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-lim-hint-rub7-${esc(pid)}">${esc(rub7Hint)}</div>
                  </div>
                </td>
                <td class="adm-col-actions" data-label="Действия">
                  <div class="adm-tbl-actions">
                    <button type="button" id="adm-lim-save-${esc(pid)}" class="adm-tbl-btn${dirty ? " is-primary" : " is-subtle"}" data-a="adm-ai-plan-limit-save" data-id="${esc(pid)}">Сохранить</button>
                    ${(it.isCustom || dirty) ? `<button type="button" class="adm-tbl-btn is-ghost-quiet" data-a="adm-ai-plan-limit-reset" data-id="${esc(pid)}">Сброс</button>` : ""}
                  </div>
                </td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>`;

    const pricesCard = priceItems.length ? `<div class="adm-section-card adm-mw-head-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap;align-items:flex-start">
        <div class="stack" style="gap:4px;flex:1 1 440px">
          <h3 class="h4" style="margin:0">Прайс API по моделям (₽ за 1M токенов)</h3>
          <div class="small muted">Единая цена для квот пользователей и отчётов админки (курс ${esc(formatRubVal(usdRubRate))} ₽/$). Столбец «Запас на «Про»» показывает ориентировочный объём при миксе 80% input / 20% output.</div>
        </div>
        <button type="button" class="btn ghost sm" data-a="adm-ai-model-price-reset-all"${anyCustomPrice ? "" : " disabled"}>Сбросить весь прайс</button>
      </div>
    </div>
    <div class="adm-table-card">
      <div class="adm-table-wrap">
        <table class="adm-users-table adm-limits-table adm-prices-table">
          <thead>
            <tr>
              <th>Модель</th>
              <th>Доступ</th>
              <th>Вход (₽/1M)</th>
              <th>Кэш (₽/1M)</th>
              <th>Выход (₽/1M)</th>
              <th>Запас на «Про»</th>
              <th class="adm-col-actions">Действия</th>
            </tr>
          </thead>
          <tbody>
            ${priceItems.map((mp) => {
              const mid = mp.modelId;
              const safeId = safeModelDomId(mid);
              const curP = buildMergedModelPriceRow(mp, mpDrafts);
              const dirty = isModelPriceDirty(mp, curP);
              const capHint = formatProCapacityHint(curP.inputRub, curP.cacheReadRub, curP.outputRub, proLimit5hRub, proLimit7dRub);
              const reqPid = mp.requiredPlan || "start";
              return `<tr>
                <td class="adm-cell-primary" data-label="Модель">
                  <div class="adm-mw-model-cell">
                    <div class="adm-plan-head">
                      <b>${esc(mp.name || mid)}</b>
                      ${mp.isCustom ? `<span class="adm-lim-custom-pill">Изменён</span>` : ""}
                    </div>
                    <div class="small muted num">${esc(mp.provider || "")}${mp.provider ? " · " : ""}${esc(mid)}</div>
                  </div>
                </td>
                <td data-label="Доступ">
                  <span class="adm-plan-pill is-${esc(reqPid)}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(mp.requiredPlanName || "Старт")}</span>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Вход (₽/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="number" min="0" max="100000" step="any" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-in" data-id="${esc(mid)}" value="${esc(curP.inputRub)}" aria-label="Цена входа за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num">по умолч. ${esc(formatRubVal(mp.defaultInputRub))}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Кэш (₽/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="number" min="0" max="100000" step="any" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-cache" data-id="${esc(mid)}" value="${esc(curP.cacheReadRub)}" aria-label="Цена чтения кэша за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num">по умолч. ${esc(formatRubVal(mp.defaultCacheReadRub))}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Выход (₽/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="number" min="0" max="500000" step="any" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-out" data-id="${esc(mid)}" value="${esc(curP.outputRub)}" aria-label="Цена выхода за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num">по умолч. ${esc(formatRubVal(mp.defaultOutputRub))}</div>
                  </div>
                </td>
                <td data-label="Запас на «Про»">
                  <div class="adm-mw-cap num" id="adm-mp-cap-${esc(safeId)}">${esc(capHint)}</div>
                </td>
                <td class="adm-col-actions" data-label="Действия">
                  <div class="adm-tbl-actions">
                    <button type="button" id="adm-mp-save-${esc(safeId)}" class="adm-tbl-btn${dirty ? " is-primary" : " is-subtle"}" data-a="adm-ai-model-price-save" data-id="${esc(mid)}">Сохранить</button>
                    ${(mp.isCustom || dirty) ? `<button type="button" class="adm-tbl-btn is-ghost-quiet" data-a="adm-ai-model-price-reset" data-id="${esc(mid)}">Сброс</button>` : ""}
                  </div>
                </td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>` : "";

    const benchCard = `<div class="adm-section-card adm-lim-bench-card">
      <div class="row between" style="gap:8px;flex-wrap:wrap">
        <h3 class="h4" style="margin:0">Ориентиры по виртуальному бюджету тарифов (1 : 5 : 25)</h3>
        <span class="small muted">Единая рублёвая экономика под реальные цены API и 20$-ориентир на Claude Opus 5.5</span>
      </div>
      <div class="adm-lim-bench-grid">
        <div class="adm-lim-bench-item">
          <div class="adm-lim-bench-top"><b>Бесплатный · 0 ₽</b><span class="num muted">Безлимит (0 ₽)</span></div>
          <div class="small muted">Открыт бесплатный <b>GigaChat 3 (0 ₽/1M)</b> — не расходует внутренний бюджет платных тарифов.</div>
        </div>
        <div class="adm-lim-bench-item">
          <div class="adm-lim-bench-top"><b>Старт · 490 ₽ (1×)</b><span class="num muted">80 ₽ / 5ч · 460 ₽ / 7д</span></div>
          <div class="small muted">Например: ~673K смеш. <b>Opus 5.5</b> или ~1.35M <b>Sonnet 5.5</b> за 7д без учёта кэша.</div>
        </div>
        <div class="adm-lim-bench-item">
          <div class="adm-lim-bench-top"><b>Про · 1 990 ₽ (5×)</b><span class="num muted">400 ₽ / 5ч · 2 300 ₽ / 7д</span></div>
          <div class="small muted">Опорный тариф: ~3.36M смеш. <b>Opus 5.5</b>, ~6.73M <b>Sonnet 5.5</b>, ~1.68M <b>Fable 5.2</b> за 7д.</div>
        </div>
        <div class="adm-lim-bench-item">
          <div class="adm-lim-bench-top"><b>Максимум · 9 900 ₽ (25×)</b><span class="num muted">Без 5ч · 11 500 ₽ / 7д</span></div>
          <div class="small muted">В 5× больше «Про» и без 5-часового окна: ~16.8M смеш. <b>Opus 5.5</b> или ~33.6M <b>Sonnet 5.5</b> за 7д.</div>
        </div>
      </div>
    </div>`;

    return `${headerCard}${tableCard}${pricesCard}${benchCard}`;
  }

  function render(opts) {
    const state = opts.state;
    const head = opts.sectionHeaderHTML("Администрирование · Оркестратор", "Аналитика ИИ и API-ключи", "admin-ai");
    const tabs = opts.subTabsHTML("admin-ai", [
      ["calls", "Аналитика вызовов"],
      ["keys", "Пул ключей и квоты"],
      ["users", "По пользователям"],
      ["limits", "Лимиты тарифов"]
    ]);

    const f = state.filters || {};
    const curWin = f.aiWindow || "24h";
    const curMod = f.aiModel || "all";
    const curCur = f.aiCurrency === "usd" ? "usd" : "rub";
    const d = state.data && state.data.aiAnalytics;
    const isRefreshing = Boolean(state && state.loading && state.loading.aiAnalytics);
    const wrapCls = isRefreshing ? "adm-wrap is-refreshing" : "adm-wrap";
    const availModels = (d && Array.isArray(d.availableModels)) ? d.availableModels : [];
    const sub = (state.subTabs && state.subTabs["admin-ai"]) || "calls";

    const controlsHTML = sub === "limits" ? "" : `<div class="adm-ai-toolbar">
      <div class="adm-filter-pills" role="group" aria-label="Период анализа">
        ${[["24h", "24 ч"], ["7d", "7 дн"], ["30d", "30 дн"], ["all", "Всё время"]].map(([id, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-ai-window" data-v="${id}" aria-pressed="${curWin === id ? "true" : "false"}">${lbl}</button>`).join("")}
      </div>
      <div class="adm-ai-toolbar-right">
        <select class="adm-inline-select" data-adm-change="ai-model" data-id="global" aria-label="Фильтр по модели">
          <option value="all"${curMod === "all" ? " selected" : ""}>Все модели</option>
          ${availModels.map((m) => `<option value="${esc(m)}"${curMod === m ? " selected" : ""}>${esc(m)}</option>`).join("")}
        </select>
        <div class="adm-ai-seg" role="group" aria-label="Валюта">
          <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-currency" data-v="rub" aria-pressed="${curCur === "rub" ? "true" : "false"}">₽</button>
          <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-currency" data-v="usd" aria-pressed="${curCur === "usd" ? "true" : "false"}">$</button>
        </div>
      </div>
    </div>`;

    if (!d) {
      return `<div class="adm-wrap">${head}${tabs}${controlsHTML}${opts.renderLoadingOrError("aiAnalytics", "Нажмите «Обновить» для загрузки аналитики оркестратора")}</div>`;
    }

    if (sub === "keys") {
      return `<div class="${wrapCls}">${head}${tabs}${controlsHTML}${renderKeysSubtab(d, curCur, opts.fmtRub, state)}</div>`;
    }
    if (sub === "users") {
      return `<div class="${wrapCls}">${head}${tabs}${controlsHTML}${renderUsersSubtab(d, curCur)}</div>`;
    }
    if (sub === "limits") {
      return `<div class="${wrapCls}">${head}${tabs}${renderLimitsSubtab(d, state)}</div>`;
    }

    const s = d.summary || {};
    const db = d.dailyBurn || {};
    const sk = d.smartKeyCapacity || {};
    const gw = d.gateway || {};
    const tel = gw.telemetry || {};
    const perfModels = Array.isArray(d.performanceByModel) ? d.performanceByModel : [];
    const ts = d.timeSeries || { buckets: [], models: [] };

    const totalCostStr = fmtMoney(s.totalCostUsd, s.totalCostRub, curCur);
    const avgDailyStr = fmtMoney(db.avgDailyCostUsd, db.avgDailyCostRub, curCur);
    const ewmaDailyStr = fmtMoney(db.ewmaDailyCostUsd, db.ewmaDailyCostRub, curCur);
    const proj30Str = fmtMoney(db.projectedMonthlyUsd, db.projectedMonthlyRub, curCur);
    const todayStr = fmtMoney(db.todayCostUsd, db.todayCostRub, curCur);
    const cacheSavedStr = fmtMoney(db.cacheSavedUsd, db.cacheSavedRub, curCur);

    const availKeys = Number(sk.availableKeys) || 0;
    const totalKeys = Number(sk.totalKeys) || 0;
    const effKeys = Number(sk.effectiveAvailableKeys) || 0;
    const unusedCnt = Number(sk.unusedKeysCount) || 0;

    // 6 верхних KPI карточек (стиль New-API + токены Вектор UI Kit)
    const kpiHTML = `<div class="adm-ai-kpi-grid">
      <div class="adm-ai-kpi-card">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Всего вызовов</span><span class="adm-ai-kpi-tag is-accent"># Запросы</span></div>
        <div class="adm-ai-kpi-val num">${Number(s.totalCalls || 0).toLocaleString("ru-RU")}</div>
        <div class="adm-ai-kpi-sub small muted num">Успешно ${s.successCalls || 0} · ср. ${fmtCompactNum(s.avgTokensPerCall || 0)} ток/вызов</div>
      </div>
      <div class="adm-ai-kpi-card">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Расход квоты</span><span class="adm-ai-kpi-tag is-confirm">Ср. ${esc(avgDailyStr)}/д</span></div>
        <div class="adm-ai-kpi-val num">${esc(totalCostStr)}</div>
        <div class="adm-ai-kpi-sub small muted num">Тренд EWMA: ${esc(ewmaDailyStr)}/день</div>
      </div>
      <div class="adm-ai-kpi-card">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Всего токенов</span><span class="adm-ai-kpi-tag is-pro">Кэш ${s.cacheHitPct || 0}%</span></div>
        <div class="adm-ai-kpi-val num">${esc(fmtCompactNum(s.totalTokens || 0))}</div>
        <div class="adm-ai-kpi-sub small muted num">Вх ${fmtCompactNum(s.inputTokens || 0)} · Вых ${fmtCompactNum(s.outputTokens || 0)}</div>
      </div>
      <div class="adm-ai-kpi-card">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Средний RPM</span><span class="adm-ai-kpi-tag is-sky">Пик ${s.peakRpm || 0}/м</span></div>
        <div class="adm-ai-kpi-val num">${Number(s.avgRpm || 0).toFixed(2)}</div>
        <div class="adm-ai-kpi-sub small muted">Запросов в минуту</div>
      </div>
      <div class="adm-ai-kpi-card">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Средний TPM</span><span class="adm-ai-kpi-tag is-gold">Поток</span></div>
        <div class="adm-ai-kpi-val num">${esc(fmtCompactNum(s.avgTpm || 0))}</div>
        <div class="adm-ai-kpi-sub small muted">Токенов в минуту</div>
      </div>
      <button type="button" class="adm-ai-kpi-card is-btn" data-a="adm-subtab" data-tab="admin-ai" data-v="keys">
        <div class="adm-ai-kpi-top"><span class="adm-ai-kpi-lbl">Доступно API / ключей</span><span class="adm-ai-kpi-tag ${availKeys > 0 ? "is-confirm" : "is-bad"} num">${sk.availabilityPct || 0}%</span></div>
        <div class="adm-ai-kpi-val num">${availKeys} / ${totalKeys}</div>
        <div class="adm-ai-kpi-sub small muted num">Эффективно: ${effKeys.toFixed(1)} · ${unusedCnt > 0 ? `в свалке: ${unusedCnt}` : `скрытых: ${sk.unknownQuotaKeysCount || 0}`}</div>
      </button>
    </div>`;

    // Полоса здоровья моделей (Performance Health)
    const srText = s.successRatePct != null ? `${Number(s.successRatePct).toFixed(2)}%` : "—";
    const srCls = s.successRatePct == null ? "is-muted" : (s.successRatePct >= 97 ? "is-good" : (s.successRatePct >= 90 ? "is-warn" : "is-bad"));
    const healthHTML = `<div class="adm-ai-health-card">
      <div class="adm-ai-health-top">
        <b>Здоровье производительности</b>
        <span class="adm-ai-health-stat">Успешность <b class="num ${srCls}">${esc(srText)}</b></span>
        <span class="adm-ai-health-stat">Задержка <b class="num">${Number(s.avgLatencySec || 0).toFixed(2)}с</b> (p95 ${Number(s.p95LatencySec || 0).toFixed(2)}с)</span>
        <span class="adm-ai-health-stat">Скорость <b class="num">${Number(s.throughputTps || 0).toFixed(1)} t/s</b></span>
        <span class="adm-ai-health-stat muted">Ретраи ${Number(tel.sameModelRetries) || 0} · Склейки ${Number(tel.streamContinuations) || 0} · 429: ${s.rateLimitedCalls || 0}</span>
      </div>
      ${perfModels.length ? `<div class="adm-ai-model-pills">
        ${perfModels.map((pm) => {
          const isPicked = curMod === pm.model;
          const mGood = pm.successRatePct >= 97 && !pm.lowStock;
          const keyTag = pm.keysTotal > 0 ? ` · ${pm.keysAvailable}/${pm.keysTotal} кл.` : "";
          return `<button type="button" class="adm-ai-model-pill${isPicked ? " is-picked" : ""}" data-a="adm-ai-pick-model" data-model="${esc(pm.model)}" title="Фильтр по модели ${esc(pm.model)}">
            <i style="background:${esc(pm.color)}"></i>
            <span>${esc(pm.model)}</span>
            <b class="num ${mGood ? "is-good" : "is-warn"}">${Number(pm.successRatePct || 0).toFixed(1)}%</b>
            ${keyTag ? `<span class="small muted num">${esc(keyTag)}</span>` : ""}
          </button>`;
        }).join("")}
      </div>` : ""}
    </div>`;

    // Двухколоночный аналитический блок: Средние дневные траты + Умный пул API/ключей
    const segDenom = Math.max(1, totalKeys);
    const exactLive = Number(sk.knownQuotaKeysCount) || 0;
    const estOrUnknownLive = Math.max(0, availKeys - exactLive);
    const cdCnt = Number(sk.cooldownKeys) || 0;
    const deadCnt = Math.max(0, totalKeys - availKeys - cdCnt);
    const vsAvgSign = (Number(db.todayVsAvgPct) || 0) > 0 ? "+" : "";

    const burnAndKeysHTML = `<div class="adm-ai-burn-grid">
      <div class="adm-section-card">
        <div class="row between" style="gap:8px;flex-wrap:wrap">
          <h2 class="h3" style="margin:0">Средний расход в день</h2>
          <span class="adm-ai-badge is-accent num">Прогноз 30д: ${esc(proj30Str)}</span>
        </div>
        <div class="adm-ai-big-metric">
          <b class="num">${esc(avgDailyStr)}<span>/день</span></b>
          <span class="small muted num">EWMA тренд: ${esc(ewmaDailyStr)}/день · за окно ${db.spanDays || 1} дн.</span>
        </div>
        <div class="adm-kv-list">
          <div class="adm-kv-row"><span class="adm-kv-key">Сегодня</span><span class="adm-kv-val num">${esc(todayStr)} (${vsAvgSign}${db.todayVsAvgPct || 0}% к ср.)</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Вызовов / токенов в день</span><span class="adm-kv-val num">${db.avgDailyCalls || 0} вызовов · ${esc(fmtCompactNum(db.avgDailyTokens || 0))} ток.</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Экономия кэшем промптов</span><span class="adm-kv-val num" style="color:var(--confirm)">${esc(cacheSavedStr)} (${s.cacheHitPct || 0}%)</span></div>
        </div>
      </div>

      <div class="adm-section-card">
        <div class="row between" style="gap:8px;flex-wrap:wrap">
          <h2 class="h3" style="margin:0">Доступность API и квот</h2>
          ${confidenceBadge(sk.runwayConfidence)}
        </div>
        <div class="adm-ai-big-metric">
          <b class="num">${availKeys} <span>из ${totalKeys}</span></b>
          <span class="small muted num">Эффективная мощность: ${effKeys.toFixed(2)} кл. · ${sk.estimatedTotalRunwayDays != null ? `запас ~${sk.estimatedTotalRunwayDays} дн.` : "мониторинг 429/ms"}</span>
        </div>
        <div class="adm-ai-cap-bar" role="img" aria-label="Распределение статусов API-ключей">
          ${exactLive > 0 ? `<i class="is-exact" style="width:${(exactLive / segDenom) * 100}%" title="Живые с точным балансом: ${exactLive}"></i>` : ""}
          ${estOrUnknownLive > 0 ? `<i class="is-unknown" style="width:${(estOrUnknownLive / segDenom) * 100}%" title="Живые (скрытая/оценочная квота): ${estOrUnknownLive}"></i>` : ""}
          ${cdCnt > 0 ? `<i class="is-cool" style="width:${(cdCnt / segDenom) * 100}%" title="Cooldown 429: ${cdCnt}"></i>` : ""}
          ${deadCnt > 0 ? `<i class="is-dead" style="width:${(deadCnt / segDenom) * 100}%" title="Исчерпаны/выключены: ${deadCnt}"></i>` : ""}
        </div>
        <div class="small muted">${esc(sk.summaryNote || "")}</div>
        <div>
          <button type="button" class="btn ghost sm" data-a="adm-subtab" data-tab="admin-ai" data-v="keys">Управление ключами (${totalKeys}${unusedCnt > 0 ? ` · в свалке ${unusedCnt}` : ""}) →</button>
        </div>
      </div>
    </div>`;

    // Верхний график: Quota / Spend Distribution (Столбцы / Области + Расход / Токены)
    const distChartType = f.aiDistChart === "area" ? "area" : "bar";
    const distMetric = f.aiDistMetric === "tokens" ? "tokens" : "cost";
    const distTotalLabel = distMetric === "tokens"
      ? `${fmtCompactNum(s.totalTokens || 0)} токенов`
      : totalCostStr;

    const distCardHTML = `<div class="adm-ai-chart-card">
      <div class="adm-ai-chart-head">
        <div>
          <h2 class="h3" style="margin:0">Распределение расхода и квот</h2>
          <div class="small muted num">Итого за период: ${esc(distTotalLabel)}</div>
        </div>
        <div class="adm-ai-chart-toggles">
          <div class="adm-ai-seg" role="group" aria-label="Метрика графика">
            <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-dist-metric" data-v="cost" aria-pressed="${distMetric === "cost" ? "true" : "false"}">Расход</button>
            <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-dist-metric" data-v="tokens" aria-pressed="${distMetric === "tokens" ? "true" : "false"}">Токены</button>
          </div>
          <div class="adm-ai-seg" role="group" aria-label="Тип графика">
            <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-dist-chart" data-v="bar" aria-pressed="${distChartType === "bar" ? "true" : "false"}">Столбцы</button>
            <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-dist-chart" data-v="area" aria-pressed="${distChartType === "area" ? "true" : "false"}">Области</button>
          </div>
        </div>
      </div>
      ${renderStackedDistChart(ts, ts.models, {
        metric: distMetric,
        currency: curCur,
        chartType: distChartType,
        activeIdx: Number.isInteger(f.aiActiveBucket) ? f.aiActiveBucket : -1,
        selectedModel: curMod
      })}
    </div>`;

    // Нижний график / таблица: Model Call Analytics (Тренд вызовов | Доли моделей | Рейтинг моделей)
    const bottomTab = ["trend", "dist", "rank"].includes(f.aiBottomTab) ? f.aiBottomTab : "trend";
    let bottomBody = "";
    if (bottomTab === "dist") {
      bottomBody = perfModels.length
        ? `<div class="adm-ai-cap-bar is-lg">
            ${perfModels.map((pm) => `<i style="width:${Math.max(1, pm.sharePct || 0)}%;background:${esc(pm.color)}" title="${esc(pm.model)}: ${pm.sharePct}%"></i>`).join("")}
          </div>
          <div class="adm-bar-list">
            ${perfModels.map((pm) => `<div class="adm-bar-row">
              <div class="row between small">
                <span><i class="adm-ai-dot" style="background:${esc(pm.color)}"></i><b>${esc(pm.model)}</b></span>
                <span class="num muted">${pm.calls} вызовов (${pm.sharePct}%) · ${fmtCompactNum(pm.totalTokens)} ток. · ${esc(fmtMoney(pm.costUsd, pm.costRub, curCur))}</span>
              </div>
              <div class="adm-bar-track"><div class="adm-bar-fill" style="width:${Math.min(100, Math.max(3, pm.sharePct || 0))}%;background:${esc(pm.color)}"></div></div>
            </div>`).join("")}
          </div>`
        : `<div class="adm-empty"><b>Нет вызовов моделей за выбранный период</b></div>`;
    } else if (bottomTab === "rank") {
      bottomBody = perfModels.length
        ? `<div class="adm-table-wrap">
            <table class="adm-users-table">
              <thead>
                <tr>
                  <th>Модель</th>
                  <th>Вызовы</th>
                  <th>Доля</th>
                  <th>Токены</th>
                  <th>Расход</th>
                  <th>В день</th>
                  <th>Успех</th>
                  <th>Задержка</th>
                  <th>Скорость</th>
                  <th>Ключи</th>
                </tr>
              </thead>
              <tbody>
                ${perfModels.map((pm) => `<tr>
                  <td class="adm-cell-primary" data-label="Модель"><span class="adm-ai-dot" style="background:${esc(pm.color)}"></span><b>${esc(pm.model)}</b></td>
                  <td class="num" data-label="Вызовы">${pm.calls.toLocaleString("ru-RU")}</td>
                  <td class="num" data-label="Доля">${pm.sharePct}%</td>
                  <td class="num" data-label="Токены">${esc(fmtCompactNum(pm.totalTokens))}</td>
                  <td class="num" data-label="Расход"><b>${esc(fmtMoney(pm.costUsd, pm.costRub, curCur))}</b></td>
                  <td class="num" data-label="В день">${esc(fmtMoney(pm.avgDailyCostUsd, pm.avgDailyCostRub, curCur))}/д</td>
                  <td class="num" data-label="Успех"><span class="adm-ai-badge ${pm.successRatePct >= 97 ? "is-good" : "is-warn"}">${Number(pm.successRatePct || 0).toFixed(1)}%</span></td>
                  <td class="num" data-label="Задержка">${Number(pm.avgLatencySec || 0).toFixed(2)}с</td>
                  <td class="num" data-label="Скорость">${Number(pm.throughputTps || 0).toFixed(1)} t/s</td>
                  <td class="num" data-label="Ключи">${pm.keysTotal > 0 ? `<span class="adm-ai-badge ${pm.lowStock ? "is-warn" : "is-good"}">${pm.keysAvailable}/${pm.keysTotal}</span>` : `<span class="small muted">—</span>`}</td>
                </tr>`).join("")}
              </tbody>
            </table>
          </div>`
        : `<div class="adm-empty"><b>Рейтинг моделей пуст</b></div>`;
    } else {
      bottomBody = renderMultiLineTrendSVG(ts, ts.models, Number.isInteger(f.aiActiveBucket) ? f.aiActiveBucket : -1, curMod);
    }

    const bottomCardHTML = `<div class="adm-ai-chart-card">
      <div class="adm-ai-chart-head">
        <div>
          <h2 class="h3" style="margin:0">Аналитика вызовов моделей</h2>
          <div class="small muted num">Всего вызовов: ${Number(s.totalCalls || 0).toLocaleString("ru-RU")} · ошибок: ${s.errorCalls || 0}</div>
        </div>
        <div class="adm-ai-seg" role="group" aria-label="Представление вызовов">
          <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-bottom-tab" data-v="trend" aria-pressed="${bottomTab === "trend" ? "true" : "false"}">Тренд вызовов</button>
          <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-bottom-tab" data-v="dist" aria-pressed="${bottomTab === "dist" ? "true" : "false"}">Доли моделей</button>
          <button type="button" class="adm-ai-seg-btn" data-a="adm-ai-bottom-tab" data-v="rank" aria-pressed="${bottomTab === "rank" ? "true" : "false"}">Рейтинг моделей</button>
        </div>
      </div>
      ${bottomBody}
    </div>`;

    return `<div class="${wrapCls}">${head}${tabs}${controlsHTML}${kpiHTML}${healthHTML}${burnAndKeysHTML}${distCardHTML}${bottomCardHTML}</div>`;
  }

  function registerActions(ACTIONS, state, deps) {
    if (!ACTIONS) return;
    ACTIONS["adm-ai-window"] = (el) => {
      const val = (el && el.dataset && el.dataset.v) || "24h";
      state.filters.aiWindow = val;
      state.filters.aiActiveBucket = -1;
      deps.loadTabData("admin-ai", true);
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-currency"] = (el) => {
      state.filters.aiCurrency = (el && el.dataset && el.dataset.v) === "usd" ? "usd" : "rub";
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-dist-chart"] = (el) => {
      state.filters.aiDistChart = (el && el.dataset && el.dataset.v) === "area" ? "area" : "bar";
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-dist-metric"] = (el) => {
      state.filters.aiDistMetric = (el && el.dataset && el.dataset.v) === "tokens" ? "tokens" : "cost";
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-bottom-tab"] = (el) => {
      const val = (el && el.dataset && el.dataset.v) || "trend";
      state.filters.aiBottomTab = ["trend", "dist", "rank"].includes(val) ? val : "trend";
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-bucket"] = (el) => {
      const raw = el && el.dataset ? el.dataset.idx : "";
      const idx = raw !== "" && raw !== undefined ? Number(raw) : -1;
      if (Number.isInteger(idx) && idx >= 0) {
        state.filters.aiActiveBucket = state.filters.aiActiveBucket === idx ? -1 : idx;
        deps.scheduleRender();
      }
    };
    ACTIONS["adm-ai-pick-model"] = (el) => {
      const m = String((el && el.dataset && el.dataset.model) || "").trim();
      if (!m) return;
      state.filters.aiModel = state.filters.aiModel === m ? "all" : m;
      state.filters.aiActiveBucket = -1;
      deps.loadTabData("admin-ai", true);
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-vault-pool"] = (el) => {
      const pool = String((el && el.dataset && el.dataset.v) || "paid").trim().toLowerCase();
      if (!POOL_META[pool]) return;
      const v = ensureVaultState(state);
      v.pool = pool;
      v.preview = null;
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-pool-filter"] = (el) => {
      const pool = String((el && el.dataset && el.dataset.v) || "all").trim().toLowerCase();
      const v = ensureVaultState(state);
      v.poolFilter = (pool === "all" || POOL_META[pool]) ? pool : "all";
      deps.scheduleRender();
    };
    ACTIONS["adm-ai-key-preview"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiKeysPreview !== "function") return;
      const v = ensureVaultState(state);
      try {
        const res = await api.aiKeysPreview({
          rawText: v.rawText || "",
          pool: v.pool || "paid",
          baseUrl: v.baseUrl || "",
          models: v.models || "",
          label: v.label || ""
        });
        v.preview = res || { count: 0, duplicates: 0, items: [] };
        deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-key-probe"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || "").trim();
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!id || !api || !deps.runAction) return;
      deps.runAction(
        () => api.aiKeyProbe(id),
        "admin-ai",
        (res) => {
          const pr = (res && res.probe) || {};
          if (pr.shouldTrash) return `Ключ не прошёл проверку и отправлен в свалку: ${pr.reason || "ошибка"}`;
          if (pr.ok === false) return `Временная ошибка проверки: ${pr.reason || "сервис недоступен"}`;
          return "Ключ проверен и активен ✓";
        }
      );
    };
    ACTIONS["adm-ai-key-trash"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || "").trim();
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!id || !api || !deps.runAction) return;
      deps.runAction(() => api.aiKeyTrash(id, "Перемещён в свалку вручную"), "admin-ai", "Ключ перемещён в свалку");
    };
    ACTIONS["adm-ai-key-restore"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || "").trim();
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!id || !api || !deps.runAction) return;
      deps.runAction(() => api.aiKeyRestore(id), "admin-ai", "Ключ восстановлен в рабочий пул");
    };
    ACTIONS["adm-ai-key-delete"] = (el) => {
      const id = String((el && el.dataset && el.dataset.id) || "").trim();
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!id || !api || !deps.runAction) return;
      deps.runAction(() => api.aiKeyDelete(id), "admin-ai", "Ключ удалён окончательно");
    };
    ACTIONS["adm-ai-key-clear-trash"] = () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || !deps.runAction) return;
      deps.runAction(
        () => api.aiKeysClearTrash("all"),
        "admin-ai",
        (res) => `Свалка очищена (удалено ключей: ${Number((res && res.deleted) || 0)})`
      );
    };
    ACTIONS["adm-ai-plan-limit-save"] = async (el) => {
      const planId = String((el && el.dataset && el.dataset.id) || "").trim().toLowerCase();
      if (!planId) return;
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.setPlanLimit !== "function") return;
      const srv = getPlanLimitServerRow(state, planId);
      if (!srv) return;
      const draftsMap = ensurePlanLimitDrafts(state);
      const cur = buildMergedPlanLimitRow(srv, draftsMap);
      const rub5 = parseRubInput(cur.limit5hRub, 1_000_000, true);
      const rub7 = parseRubInput(cur.limit7dRub, 10_000_000, true);
      if (![rub5, rub7].every((n) => Number.isFinite(n) && n >= 0)) {
        if (deps.toast) deps.toast("Укажите корректный неотрицательный бюджет в рублях.", { tone: "bad" });
        return;
      }
      try {
        const res = await api.setPlanLimit(planId, {
          has5hLimit: !!cur.has5hLimit,
          limit5hRub: Math.round(rub5 * 100) / 100,
          limit7dRub: Math.round(rub7 * 100) / 100
        });
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.planLimits = res.items;
        }
        delete draftsMap[planId];
        if (deps.toast) deps.toast(`Бюджет тарифа «${srv.name || planId}» сохранён`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-plan-limit-reset"] = async (el) => {
      const planId = String((el && el.dataset && el.dataset.id) || "").trim().toLowerCase();
      if (!planId) return;
      const draftsMap = ensurePlanLimitDrafts(state);
      const srv = getPlanLimitServerRow(state, planId);
      if (srv && !srv.isCustom) {
        delete draftsMap[planId];
        if (deps.scheduleRender) deps.scheduleRender();
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetPlanLimits !== "function") return;
      try {
        const res = await api.resetPlanLimits(planId);
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.planLimits = res.items;
        }
        delete draftsMap[planId];
        if (deps.toast) deps.toast(`Бюджет тарифа «${(srv && srv.name) || planId}» сброшен к рекомендуемому`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-plan-limit-reset-all"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetPlanLimits !== "function") return;
      try {
        const res = await api.resetPlanLimits("all");
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.planLimits = res.items;
        }
        state.drafts = state.drafts || {};
        state.drafts.planLimits = {};
        if (deps.toast) deps.toast("Бюджеты всех тарифов сброшены к рекомендуемым");
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-model-price-save"] = async (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim().toLowerCase();
      if (!modelId) return;
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.setModelPrice !== "function") return;
      const srv = getModelPriceServerRow(state, modelId);
      if (!srv) return;
      const mpDrafts = ensureModelPriceDrafts(state);
      const curP = buildMergedModelPriceRow(srv, mpDrafts);
      const inR = parseRubInput(curP.inputRub, 100_000, false);
      const crR = parseRubInput(curP.cacheReadRub, 100_000, false);
      const outR = parseRubInput(curP.outputRub, 500_000, false);
      if (![inR, crR, outR].every((n) => Number.isFinite(n))) {
        if (deps.toast) deps.toast("Укажите корректные цены модели в ₽ за 1M токенов.", { tone: "bad" });
        return;
      }
      try {
        const res = await api.setModelPrice(modelId, {
          inputRub: inR,
          cacheReadRub: crR,
          outputRub: outR
        });
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.modelPrices = res.items;
        }
        delete mpDrafts[modelId];
        if (deps.toast) deps.toast(`Прайс «${srv.name || modelId}» сохранён (${formatRubVal(inR)} / ${formatRubVal(crR)} / ${formatRubVal(outR)} ₽)`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-model-price-reset"] = async (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim().toLowerCase();
      if (!modelId) return;
      const mpDrafts = ensureModelPriceDrafts(state);
      const srv = getModelPriceServerRow(state, modelId);
      if (srv && !srv.isCustom) {
        delete mpDrafts[modelId];
        if (deps.scheduleRender) deps.scheduleRender();
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetModelPrices !== "function") return;
      try {
        const res = await api.resetModelPrices(modelId);
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.modelPrices = res.items;
        }
        delete mpDrafts[modelId];
        if (deps.toast) deps.toast(`Прайс «${(srv && srv.name) || modelId}» сброшен к умолчанию`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-model-price-reset-all"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetModelPrices !== "function") return;
      try {
        const res = await api.resetModelPrices("all");
        if (res && Array.isArray(res.items)) {
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          state.data.aiAnalytics.modelPrices = res.items;
        }
        state.drafts = state.drafts || {};
        state.drafts.modelPrices = {};
        if (deps.toast) deps.toast("Прайс всех моделей сброшен к базовым значениям");
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
  }

  function registerForms(FORMS, state, deps) {
    if (!FORMS) return;
    FORMS["adm-ai-keys-add"] = async (form) => {
      const v = ensureVaultState(state);
      const q = (n) => (form && form.querySelector ? form.querySelector(`[name='${n}']`) : null);
      const rawEl = q("rawText");
      const baseEl = q("baseUrl");
      const modEl = q("models");
      const lblEl = q("label");
      const probeEl = q("probe");
      const rawText = rawEl ? String(rawEl.value || "") : String(v.rawText || "");
      const baseUrl = baseEl ? String(baseEl.value || "").trim() : String(v.baseUrl || "").trim();
      const models = modEl ? String(modEl.value || "").trim() : String(v.models || "").trim();
      const label = lblEl ? String(lblEl.value || "").trim() : String(v.label || "").trim();
      const probe = probeEl ? !!probeEl.checked : (v.probe !== false);

      v.rawText = rawText;
      v.baseUrl = baseUrl;
      v.models = models;
      v.label = label;
      v.probe = probe;

      if (!rawText.trim()) {
        if (deps && deps.toast) deps.toast("Вставьте хотя бы один API-ключ.", { tone: "bad" });
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiKeysAdd !== "function") return;

      v.busy = true;
      deps.scheduleRender();
      try {
        const res = await api.aiKeysAdd({
          rawText,
          pool: v.pool || "paid",
          baseUrl,
          models,
          label,
          probe
        });
        v.lastResult = res || null;
        if ((res && (res.added || 0) > 0) || (res && (res.trashedOnAdd || 0) > 0)) {
          v.rawText = "";
          v.preview = null;
        }
        if (deps.toast) {
          const added = Number((res && res.added) || 0);
          const dead = Number((res && res.trashedOnAdd) || 0);
          const dups = Number((res && res.duplicates) || 0);
          deps.toast(`Добавлено: ${added}${dead ? `, в свалку: ${dead}` : ""}${dups ? `, дублей: ${dups}` : ""}`);
        }
        if (deps.loadTabData) deps.loadTabData("admin-ai", true);
      } catch (e) {
        if (deps && deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      } finally {
        v.busy = false;
        deps.scheduleRender();
      }
    };
  }

  function handleInput(el, state) {
    if (!el || !el.dataset) return false;
    const kind = el.dataset.admInput;
    if (!kind) return false;
    if (kind === "ai-model-price-in" || kind === "ai-model-price-cache" || kind === "ai-model-price-out") {
      const modelId = String(el.dataset.id || "").trim().toLowerCase();
      if (!modelId) return false;
      const srv = getModelPriceServerRow(state, modelId);
      if (!srv) return false;
      const mpDrafts = ensureModelPriceDrafts(state);
      const curP = buildMergedModelPriceRow(srv, mpDrafts);
      const rawVal = String(el.value || "");
      if (kind === "ai-model-price-in") curP.inputRub = rawVal;
      else if (kind === "ai-model-price-cache") curP.cacheReadRub = rawVal;
      else curP.outputRub = rawVal;
      mpDrafts[modelId] = curP;

      const safeId = safeModelDomId(modelId);
      const doc = root.document;
      if (doc && typeof doc.getElementById === "function") {
        const { proLimit5hRub, proLimit7dRub, opusBlended } = getProLimitsContext(state);
        const capEl = doc.getElementById(`adm-mp-cap-${safeId}`);
        if (capEl) {
          capEl.textContent = formatProCapacityHint(
            curP.inputRub,
            curP.cacheReadRub,
            curP.outputRub,
            proLimit5hRub,
            proLimit7dRub
          );
        }
        const saveBtn = doc.getElementById(`adm-mp-save-${safeId}`);
        if (saveBtn && saveBtn.classList) {
          const dirty = isModelPriceDirty(srv, curP);
          saveBtn.classList.toggle("is-primary", dirty);
          saveBtn.classList.toggle("is-subtle", !dirty);
        }
        if (modelId === "claude-opus-5-5") {
          const planItems = (state && state.data && state.data.aiAnalytics && Array.isArray(state.data.aiAnalytics.planLimits))
            ? state.data.aiAnalytics.planLimits
            : [];
          const draftsMap = ensurePlanLimitDrafts(state);
          planItems.forEach((pit) => {
            if (!pit || !pit.planId) return;
            const curLim = buildMergedPlanLimitRow(pit, draftsMap);
            const h5 = doc.getElementById(`adm-lim-hint-rub5-${pit.planId}`);
            if (h5) h5.textContent = formatLimitRubHint(curLim.limit5hRub, curLim.has5hLimit, opusBlended);
            const h7 = doc.getElementById(`adm-lim-hint-rub7-${pit.planId}`);
            if (h7) h7.textContent = formatLimitRubHint(curLim.limit7dRub, true, opusBlended);
          });
        }
      }
      return true;
    }
    if (kind.startsWith("ai-plan-limit-")) {
      const planId = String(el.dataset.id || "").trim().toLowerCase();
      if (!planId) return false;
      const srv = getPlanLimitServerRow(state, planId);
      if (!srv) return false;
      const draftsMap = ensurePlanLimitDrafts(state);
      const cur = buildMergedPlanLimitRow(srv, draftsMap);
      const rawVal = String(el.value || "");
      if (kind === "ai-plan-limit-rub5") cur.limit5hRub = rawVal;
      else if (kind === "ai-plan-limit-rub7") cur.limit7dRub = rawVal;
      draftsMap[planId] = cur;

      const doc = root.document;
      if (doc && typeof doc.getElementById === "function") {
        const { proLimit5hRub, proLimit7dRub, opusBlended } = getProLimitsContext(state);
        const h5 = doc.getElementById(`adm-lim-hint-rub5-${planId}`);
        if (h5) h5.textContent = formatLimitRubHint(cur.limit5hRub, cur.has5hLimit, opusBlended);
        const h7 = doc.getElementById(`adm-lim-hint-rub7-${planId}`);
        if (h7) h7.textContent = formatLimitRubHint(cur.limit7dRub, true, opusBlended);
        const saveBtn = doc.getElementById(`adm-lim-save-${planId}`);
        if (saveBtn && saveBtn.classList) {
          const dirty = isPlanLimitDirty(srv, cur);
          saveBtn.classList.toggle("is-primary", dirty);
          saveBtn.classList.toggle("is-subtle", !dirty);
        }
        if (planId === "pro") {
          const priceItems = (state && state.data && state.data.aiAnalytics && Array.isArray(state.data.aiAnalytics.modelPrices))
            ? state.data.aiAnalytics.modelPrices
            : [];
          const mpDrafts = ensureModelPriceDrafts(state);
          priceItems.forEach((mp) => {
            if (!mp || !mp.modelId) return;
            const curP = buildMergedModelPriceRow(mp, mpDrafts);
            const capEl = doc.getElementById(`adm-mp-cap-${safeModelDomId(mp.modelId)}`);
            if (capEl) {
              capEl.textContent = formatProCapacityHint(
                curP.inputRub,
                curP.cacheReadRub,
                curP.outputRub,
                proLimit5hRub,
                proLimit7dRub
              );
            }
          });
        }
      }
      return true;
    }
    if (!kind.startsWith("ai-key-")) return false;
    const v = ensureVaultState(state);
    const val = String(el.value || "");
    if (kind === "ai-key-raw") {
      v.rawText = val;
      v.preview = null;
      const doc = root.document;
      const tip = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-ai-vault-live-preview") : null;
      if (tip) tip.innerHTML = renderLivePreviewHTML(val, v.pool, null);
      return true;
    }
    if (kind === "ai-key-base") { v.baseUrl = val; v.preview = null; return true; }
    if (kind === "ai-key-models") { v.models = val; v.preview = null; return true; }
    if (kind === "ai-key-label") { v.label = val; return true; }
    return false;
  }

  function handleChange(el, state, deps) {
    if (!el || !el.dataset) return false;
    const kind = el.dataset.admChange;
    if (kind === "ai-key-probe") {
      ensureVaultState(state).probe = !!el.checked;
      return true;
    }
    if (kind === "ai-plan-limit-has5h") {
      const planId = String(el.dataset.id || "").trim().toLowerCase();
      if (!planId) return false;
      const srv = getPlanLimitServerRow(state, planId);
      if (!srv) return false;
      const draftsMap = ensurePlanLimitDrafts(state);
      const cur = draftsMap[planId] || buildMergedPlanLimitRow(srv, draftsMap);
      cur.has5hLimit = !!el.checked;
      draftsMap[planId] = cur;
      if (deps && typeof deps.scheduleRender === "function") deps.scheduleRender();
      return true;
    }
    return false;
  }

  EGE._adminAi = {
    render,
    registerActions,
    registerForms,
    handleInput,
    handleChange,
    detectClientKeysSummary,
    fmtCompactNum,
    fmtMoney
  };
})();
