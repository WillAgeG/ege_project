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

  function pickNonOverlappingXTicks(buckets, xAt, maxTicks, nThresholdForEndAnchors) {
    const list = Array.isArray(buckets) ? buckets : [];
    const n = list.length;
    if (n <= 0) return [];
    if (n === 1) return [0];
    const nThresh = Number.isFinite(nThresholdForEndAnchors) ? nThresholdForEndAnchors : 8;
    const estW = (lbl) => Math.max(24, String(lbl || "").length * 6.9);
    const spanFor = (idx) => {
      const b = list[idx];
      const w = estW(b && b.label);
      const x = xAt(idx);
      const anchor = idx === 0 && n > nThresh ? "start" : (idx === n - 1 && n > nThresh ? "end" : "middle");
      if (anchor === "start") return { left: x, right: x + w };
      if (anchor === "end") return { left: x - w, right: x };
      return { left: x - w / 2, right: x + w / 2 };
    };
    const candidates = tickIndices(n, maxTicks);
    const firstIdx = candidates[0];
    const lastIdx = candidates[candidates.length - 1];
    const out = [firstIdx];
    let prevRight = spanFor(firstIdx).right;
    const lastSpan = spanFor(lastIdx);
    const lastLeft = lastSpan.left;
    for (let k = 1; k < candidates.length - 1; k += 1) {
      const idx = candidates[k];
      const sp = spanFor(idx);
      if (sp.left >= prevRight + 14 && sp.right <= lastLeft - 14) {
        out.push(idx);
        prevRight = sp.right;
      }
    }
    if (lastIdx !== firstIdx && (lastLeft >= prevRight + 6 || out.length === 1)) {
      out.push(lastIdx);
    }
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

  const MODEL_PROVIDER_META = {
    anthropic: { label: "Anthropic (Claude)", short: "Claude", tone: "amber" },
    gemini: { label: "Google Gemini", short: "Gemini", tone: "violet" },
    openai: { label: "OpenAI (ChatGPT)", short: "ChatGPT", tone: "blue" },
    deepseek: { label: "DeepSeek", short: "DeepSeek", tone: "emerald" },
    gigachat: { label: "GigaChat", short: "GigaChat", tone: "emerald" },
    custom: { label: "Другой / OpenRouter", short: "Другие", tone: "slate" }
  };

  const TONE_HEX_MAP = {
    amber: "#D97706",
    gold: "#D97706",
    violet: "#7C3AED",
    indigo: "#4F46E5",
    pro: "#7C3AED",
    blue: "#2563EB",
    accent: "#2563EB",
    sky: "#0284C7",
    emerald: "#16A34A",
    confirm: "#16A34A",
    rose: "#E11D48",
    slate: "#64748B"
  };

  const PLAN_LABELS_RU = {
    free: "Бесплатный",
    start: "Старт",
    pro: "Про",
    ultra: "Максимум"
  };

  function toneColorHex(tone) {
    return TONE_HEX_MAP[String(tone || "").trim().toLowerCase()] || TONE_HEX_MAP.slate;
  }

  function normalizeProviderKeyClient(rawProvider, modelId) {
    const raw = String(rawProvider || "").trim().toLowerCase();
    const aliasMap = {
      claude: "anthropic",
      anthropic: "anthropic",
      google: "gemini",
      gemini: "gemini",
      gemma: "gemini",
      openai: "openai",
      gpt: "openai",
      chatgpt: "openai",
      deepseek: "deepseek",
      sber: "gigachat",
      gigachat: "gigachat",
      openrouter: "custom",
      other: "custom",
      custom: "custom"
    };
    if (aliasMap[raw]) return aliasMap[raw];
    const mid = String(modelId || "").trim().toLowerCase();
    const core = mid.includes("/") ? mid.split("/", 2)[1].trim() : mid;
    if (mid.startsWith("anthropic/") || core.startsWith("claude") || /claude|opus|sonnet|haiku|fable/.test(mid)) return "anthropic";
    if (mid.startsWith("google/") || core.startsWith("gemini") || core.startsWith("gemma") || /gemini|gemma|orchestrator/.test(mid)) return "gemini";
    if (mid.startsWith("openai/") || /^(gpt|chatgpt|o1|o3|o4)/.test(core) || /\bgpt-|\bo3-|\bo4-/.test(mid)) return "openai";
    if (mid.startsWith("deepseek/") || mid.includes("deepseek")) return "deepseek";
    if (mid.includes("gigachat")) return "gigachat";
    return "custom";
  }

  function prettyModelNameClient(modelId) {
    let raw = String(modelId || "").trim();
    if (!raw) return "";
    if (raw.includes("/")) raw = raw.split("/").pop();
    raw = raw.replace(/:free$/i, "");
    const parts = raw.split(/[-_]+/).filter(Boolean);
    const fixed = [];
    const upperMap = { gpt: "GPT", llm: "LLM", ai: "AI", r1: "R1", v3: "V3", v4: "V4", o1: "o1", o3: "o3", o4: "o4" };
    const titleWords = {
      claude: "Claude", gemini: "Gemini", gemma: "Gemma", deepseek: "DeepSeek", gigachat: "GigaChat",
      opus: "Opus", sonnet: "Sonnet", haiku: "Haiku", fable: "Fable", astra: "Astra",
      neon: "Neon", flash: "Flash", lite: "Lite", mini: "Mini", nano: "Nano",
      pro: "Pro", max: "Max", ultra: "Ultra", turbo: "Turbo", preview: "Preview",
      reasoning: "Reasoning", thinking: "Thinking", harness: "Harness", orchestrator: "Orchestrator"
    };
    for (let i = 0; i < parts.length; i += 1) {
      const p = parts[i];
      const low = p.toLowerCase();
      if (/^\d{8}$/.test(p)) continue;
      if (upperMap[low]) { fixed.push(upperMap[low]); continue; }
      if (titleWords[low]) { fixed.push(titleWords[low]); continue; }
      if (/^\d+$/.test(p) && i + 1 < parts.length && /^\d{1,2}$/.test(parts[i + 1]) && Number(p) <= 20) {
        fixed.push(`${p}.${parts[i + 1]}`);
        i += 1;
        continue;
      }
      fixed.push(p.charAt(0).toUpperCase() + p.slice(1));
    }
    return fixed.join(" ") || String(modelId || "").trim();
  }

  function inferModelMetaClient(modelId) {
    const clean = String(modelId || "").trim();
    const low = clean.toLowerCase();
    const core = clean.includes("/") ? clean.split("/", 2)[1].trim() : clean;
    const coreLow = core.toLowerCase();
    const provider = normalizeProviderKeyClient("", clean);
    const meta = MODEL_PROVIDER_META[provider] || MODEL_PROVIDER_META.custom;
    let tone = meta.tone;
    if (provider === "custom" && low.endsWith(":free")) tone = "emerald";

    let requiredPlan = "start";
    if (provider === "gigachat" || low.endsWith(":free")) requiredPlan = "free";
    else if (provider === "anthropic" && (/opus|fable/.test(coreLow))) requiredPlan = "pro";
    else if (provider === "openai" && (/astra|o1-pro|gpt-5-pro|o3-pro/.test(coreLow))) requiredPlan = "pro";

    let thinkingLevels = [];
    let defaultEffort = "";
    let contextWindow = 128000;
    let sub = meta.short;
    let badge = low.endsWith(":free") ? "Бесплатно" : "";

    if (provider === "anthropic") {
      const isOpus = /opus|fable/.test(coreLow);
      const isSonnet = coreLow.includes("sonnet");
      const isHaiku = coreLow.includes("haiku");
      const verMatch = coreLow.match(/(?:claude-|sonnet-|opus-|haiku-|fable-)(\d+)/) || coreLow.match(/(\d+)[.-](\d+)/);
      const major = verMatch ? Number(verMatch[1]) : 4;
      contextWindow = major >= 5 ? 1000000 : 200000;
      if (isOpus) { thinkingLevels = ["Low", "Medium", "High", "XHigh", "Max"]; defaultEffort = "High"; }
      else if (isSonnet) { thinkingLevels = ["Low", "Medium", "High", "XHigh"]; defaultEffort = "Medium"; }
      else { thinkingLevels = ["Low", "Medium", "High"]; defaultEffort = "Low"; }
      sub = isHaiku ? "Быстрая" : "Anthropic";
    } else if (provider === "gemini") {
      const isGemma = coreLow.includes("gemma");
      const isLite = coreLow.includes("lite");
      contextWindow = isGemma ? 128000 : 1000000;
      if (!isGemma) {
        thinkingLevels = ["Low", "Medium", "High"];
        defaultEffort = (isLite || /3[.-]5-flash/.test(coreLow)) ? "Low" : "Medium";
      }
      sub = isGemma ? "Google Open" : "Google";
    } else if (provider === "openai") {
      const isReasoning = /gpt-5|gpt-6|\bo1|\bo3|\bo4/.test(coreLow);
      const isProTier = /astra|o1-pro|gpt-5-pro|o3-pro/.test(coreLow);
      if (isReasoning) {
        thinkingLevels = ["Low", "Medium", "High", "XHigh"];
        defaultEffort = (isProTier || /^(o1|o3)/.test(coreLow)) ? "High" : "Medium";
      }
      contextWindow = coreLow.includes("astra") ? 1000000 : ((coreLow.includes("gpt-5") || coreLow.includes("gpt-6")) ? 400000 : 128000);
      sub = "OpenAI";
    } else if (provider === "deepseek") {
      thinkingLevels = ["Low", "Medium", "High"];
      defaultEffort = "Medium";
      sub = "DeepSeek";
    } else if (provider === "gigachat") {
      sub = "Сбер";
      badge = "Бесплатно";
    } else {
      sub = low.endsWith(":free") ? "OpenRouter Free" : (clean.includes("/") ? "OpenRouter" : "AI");
    }

    return {
      modelId: clean,
      name: prettyModelNameClient(clean),
      apiModel: clean,
      provider,
      providerLabel: meta.label,
      tone,
      requiredPlan,
      thinkingLevels,
      defaultEffort,
      contextWindow,
      sub,
      badge
    };
  }

  function buildKeysByModelMap(d) {
    const byModelList = (d && d.smartKeyCapacity && Array.isArray(d.smartKeyCapacity.byModel))
      ? d.smartKeyCapacity.byModel
      : [];
    const out = {};
    byModelList.forEach((bm) => {
      const key = String((bm && (bm.model || bm.modelId)) || "").trim().toLowerCase();
      if (key) out[key] = bm;
    });
    return out;
  }

  function applyCatalogResponse(state, res) {
    if (!state || !res || typeof res !== "object") return;
    state.data = state.data || {};
    state.data.aiAnalytics = state.data.aiAnalytics || {};
    const aa = state.data.aiAnalytics;
    if (Array.isArray(res.items)) {
      aa.modelCatalog = res.items;
      const seen = new Set();
      res.items.forEach((m) => {
        if (m && m.enabled !== false && m.id) seen.add(String(m.id));
      });
      if (Array.isArray(aa.performanceByModel)) {
        aa.performanceByModel.forEach((pm) => {
          if (pm && pm.model) seen.add(String(pm.model));
        });
      }
      aa.availableModels = Array.from(seen).sort();
    }
    if (res.defaultModelId !== undefined) aa.defaultModelId = res.defaultModelId;
    if (Array.isArray(res.modelPrices)) aa.modelPrices = res.modelPrices;
  }

  function emptyModelFormState() {
    return {
      editingId: "",
      modelId: "",
      name: "",
      apiModel: "",
      provider: "",
      requiredPlan: "",
      sub: "",
      badge: "",
      tone: "",
      thinkingCsv: "",
      defaultEffort: "",
      contextWindow: "",
      baseUrl: "",
      recommended: false,
      isDefault: false,
      enabled: true
    };
  }

  function ensureModelCatalogState(state) {
    state.aiModelCatalog = state.aiModelCatalog || {};
    const mc = state.aiModelCatalog;
    if (!mc.providerFilter) mc.providerFilter = "all";
    if (!mc.statusFilter) mc.statusFilter = "all";
    if (mc.searchQ === undefined) mc.searchQ = "";
    if (!mc.form || typeof mc.form !== "object") mc.form = emptyModelFormState();
    return mc;
  }

  function renderModelFormPreviewHTML(form) {
    const rawId = String((form && form.modelId) || "").trim();
    if (!rawId) {
      return `<span class="small muted">Введите ID модели (например <code>claude-opus-4-6</code>, <code>gemini-2.5-pro</code>, <code>gpt-5</code> или <code>anthropic/claude-sonnet-4.6</code>) — провайдер, размышления, окно контекста и тариф подставятся автоматически.</span>`;
    }
    const inf = inferModelMetaClient(rawId);
    const provider = form.provider ? normalizeProviderKeyClient(form.provider, rawId) : inf.provider;
    const pMeta = MODEL_PROVIDER_META[provider] || MODEL_PROVIDER_META.custom;
    const tone = form.tone || (form.provider ? pMeta.tone : inf.tone);
    const plan = form.requiredPlan || inf.requiredPlan;
    const planLbl = PLAN_LABELS_RU[plan] || plan;
    const name = String(form.name || "").trim() || inf.name;
    const thinkingList = String(form.thinkingCsv || "").trim()
      ? String(form.thinkingCsv).split(",").map((s) => s.trim()).filter(Boolean)
      : inf.thinkingLevels;
    const ctxVal = Number(form.contextWindow) > 0 ? Number(form.contextWindow) : inf.contextWindow;
    const ctxLbl = ctxVal >= 1000000 ? `${(ctxVal / 1000000).toFixed(1).replace(/\.0$/, "")}M` : `${Math.round(ctxVal / 1000)}K`;
    const thinkLbl = thinkingList.length ? `Размышления: ${thinkingList.join(" / ")}` : "Быстрая (без reasoning)";
    return `<span class="adm-ai-dot" style="background:${toneColorHex(tone)};margin-right:6px;vertical-align:middle"></span><b>${esc(name)}</b> · <span class="small muted">${esc(pMeta.label)} · Тариф: <b>${esc(planLbl)}</b> · Контекст: <span class="num">${esc(ctxLbl)}</span> · ${esc(thinkLbl)}</span>`;
  }

  function pickBenchmarkModelRow(priceItems) {
    const items = Array.isArray(priceItems) ? priceItems.filter(Boolean) : [];
    if (!items.length) return null;
    const enabled = items.filter((it) => it.enabled !== false);
    const pool = enabled.length ? enabled : items;
    return pool.find((it) => it.modelId === "claude-opus-5-5")
      || pool.find((it) => /opus|fable|astra|sonnet|gpt-6|gpt-5|\bpro\b/i.test(`${it.modelId || ""} ${it.name || ""}`) && Number(it.outputRub) > 0)
      || pool.find((it) => Number(it.outputRub) > 0)
      || pool[0]
      || null;
  }

  function inferClientProvider(tok, lineCtx, pool) {
    if (tok.startsWith("sk-teamo-")) return "TeamoRouter";
    if (tok.startsWith("AIza") || tok.startsWith("AQ.")) return "Google Gemini";
    if (tok.startsWith("sk-or-")) return "OpenRouter";
    if (tok.startsWith("sk-ant-")) return "Anthropic Claude";
    if (tok.startsWith("gsk_")) return "Groq";
    if (tok.startsWith("xai-")) return "xAI Grok";
    const ctx = String(lineCtx || "").toLowerCase();
    if (ctx.includes("teamorouter") || ctx.includes("teamo")) return "TeamoRouter";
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

    const xTicks = pickNonOverlappingXTicks(buckets, (i) => padL + (i + 0.5) * slotW, n > 16 ? 8 : 10, 8);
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
      ${inspItems ? `<div class="adm-ai-tip-chips">${inspItems}</div>` : `<span class="muted">${buckets.every((b) => !(Number(b.totalCalls) > 0)) ? "Вызовов за выбранный период ещё не было — переключите окно на «7 дн» или «Всё время»" : "Вызовов за интервал не было"}</span>`}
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

    const xTicks = pickNonOverlappingXTicks(buckets, (i) => padL + (n === 1 ? plotW / 2 : (i * plotW) / denomX), 8, 6);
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
    const fmtEtaShort = (secRaw) => {
      const sec = Math.round(Number(secRaw) || 0);
      if (!(sec > 0)) return "";
      const totalMin = Math.max(1, Math.ceil(sec / 60));
      const days = Math.floor(totalMin / (24 * 60));
      const remMin = totalMin % (24 * 60);
      const hours = Math.floor(remMin / 60);
      const mins = remMin % 60;
      if (days > 0) return hours > 0 ? `${days} д ${hours} ч` : `${days} д`;
      if (hours > 0) return mins > 0 ? `${hours} ч ${mins} мин` : `${hours} ч`;
      return `${mins} мин`;
    };
    const userIdOf = (u) => {
      if (u && u.userId != null && Number(u.userId) > 0) return String(u.userId);
      const oid = String((u && u.ownerId) || "");
      const m = /^user-(\d+)$/.exec(oid);
      return m ? m[1] : "";
    };
    return `<div class="adm-section-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap">
        <div>
          <h2 class="h3" style="margin:0">Расход оркестратора по пользователям</h2>
          <div class="small muted">Среднее за ${db.spanDays || 1} дн. · маржа = месячный тариф − расход ИИ за выбранный период</div>
        </div>
        <span class="small muted num">Пользователей: ${rows.length}</span>
      </div>
      <div class="adm-table-wrap">
        <table class="adm-users-table">
          <thead>
            <tr>
              <th>Пользователь</th>
              <th>Тариф ИИ</th>
              <th>Доступно (5ч / 7д)</th>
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
              const uidVal = userIdOf(u);
              let balHTML = `<span class="small muted">—</span>`;
              if (q) {
                const lim5 = Number(q.limit5hRub) || 0;
                const lim7 = Number(q.limit7dRub) || 0;
                const has5 = Boolean(q.has5hLimit) && lim5 > 0;
                const used5 = Number(q.used5hRub) || 0;
                const used7 = Number(q.used7dRub) || 0;
                const rem5 = q.remaining5hRub != null ? Number(q.remaining5hRub) : Math.max(0, lim5 - used5);
                const rem7 = q.remaining7dRub != null ? Number(q.remaining7dRub) : Math.max(0, lim7 - used7);
                const eta5 = fmtEtaShort(q.resetIn5hSec);
                const eta7 = fmtEtaShort(q.resetIn7dSec);
                const pctStyle = (pct) => (pct <= 0 ? ' style="color:var(--bad);font-weight:700"' : (pct <= 25 ? ' style="color:var(--warn, #d97706);font-weight:700"' : ""));
                const p5 = q.remaining5hPct != null ? Number(q.remaining5hPct) : 100;
                const p7 = q.remaining7dPct != null ? Number(q.remaining7dPct) : 100;
                const tip = `Потрачено: 5ч ${formatRubVal(used5)} ₽ · 7д ${formatRubVal(used7)} ₽`;
                let linesHtml = "";
                if (!has5 && lim7 <= 0) {
                  linesHtml = `<span class="small muted">${q.isCustomQuota ? "Безлимит (свой)" : "Безлимит"}</span>`;
                } else {
                  const l5 = has5
                    ? `<div class="small num"${pctStyle(p5)}>5ч: <b>${esc(formatRubVal(rem5))}</b> / ${esc(formatRubVal(lim5))} ₽ (${p5}%)${eta5 ? ` <span class="muted">· ↻ ${esc(eta5)}</span>` : ""}</div>`
                    : `<div class="small muted num">5ч: без лимита</div>`;
                  const l7 = lim7 > 0
                    ? `<div class="small muted num"${pctStyle(p7)}>7д: <b>${esc(formatRubVal(rem7))}</b> / ${esc(formatRubVal(lim7))} ₽ (${p7}%)${eta7 ? ` <span class="muted">· ↻ ${esc(eta7)}</span>` : ""}</div>`
                    : "";
                  linesHtml = `${l5}${l7}`;
                }
                const customBadge = q.isCustomQuota ? `<span class="adm-quota-custom-pill">Свой лимит</span>` : "";
                const hasUsage = used5 > 0 || used7 > 0 || (Number(q.resetIn5hSec) || 0) > 0 || (Number(q.resetIn7dSec) || 0) > 0;
                const resetBtn = uidVal
                  ? `<button type="button" class="adm-tbl-btn is-chip-action adm-quota-reset-btn${hasUsage ? " is-has-usage" : ""}" data-a="adm-user-quota-reset-quick" data-id="${esc(uidVal)}" data-name="${esc(u.displayName || u.ownerId)}" data-from-tab="admin-ai" title="Сбросить расход 5ч и 7д">↻ Сброс</button>`
                  : "";
                const editBtn = uidVal
                  ? `<button type="button" class="adm-tbl-btn is-chip-action" data-a="adm-user-quota-open" data-id="${esc(uidVal)}" data-name="${esc(u.displayName || u.ownerId)}" data-from-tab="admin-ai">± Лимиты</button>`
                  : "";
                balHTML = `<div class="stack" style="gap:3px" title="${esc(tip)}">${linesHtml}${(customBadge || resetBtn || editBtn) ? `<div class="row" style="gap:5px;flex-wrap:wrap;margin-top:2px">${customBadge}${resetBtn}${editBtn}</div>` : ""}</div>`;
              }
              return `<tr>
                <td class="adm-cell-primary" data-label="Пользователь">
                  <b>${esc(u.displayName || u.ownerId)}</b>
                  <div class="small muted">${esc(u.phone || (u.username ? "@" + u.username : u.ownerId))}</div>
                </td>
                <td data-label="Тариф ИИ"><span class="adm-plan-pill is-${esc(u.planId || "free")}">${esc(u.planName || "Бесплатный")}</span>${u.planPriceRub ? `<div class="small muted num">${Number(u.planPriceRub).toLocaleString("ru-RU")} ₽</div>` : ""}</td>
                <td data-label="Доступно (5ч / 7д)">${balHTML}</td>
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

  function ensurePricingSettingsDraft(state) {
    if (!state.drafts) state.drafts = {};
    const d = (state && state.data && state.data.aiAnalytics) || null;
    const rawSrv = (d && d.pricingSettings) || {};
    const defRate = Number(rawSrv.defaultUsdRubRate || 95) || 95;
    const cbrRate = rawSrv.cbrUsdRubRate != null && Number(rawSrv.cbrUsdRubRate) > 0 ? Number(rawSrv.cbrUsdRubRate) : null;
    const srvMode = rawSrv.rateMode === "manual" ? "manual" : "cbr";
    const srvRate = Number(rawSrv.usdRubRate || (d && d.usdRubRate) || cbrRate || defRate) || defRate;
    const srv = {
      discountPct: Number(rawSrv.discountPct || 0),
      discountMultiplier: Number(rawSrv.discountMultiplier || 1),
      usdRubRate: srvRate,
      defaultUsdRubRate: defRate,
      rateMode: srvMode,
      rateSource: String(rawSrv.rateSource || (srvMode === "manual" ? "manual" : (cbrRate ? "cbr" : "fallback"))),
      cbrUsdRubRate: cbrRate,
      cbrRateDate: String(rawSrv.cbrRateDate || ""),
      cbrFetchedAt: String(rawSrv.cbrFetchedAt || ""),
      manualUsdRubRate: rawSrv.manualUsdRubRate != null ? Number(rawSrv.manualUsdRubRate) : (srvMode === "manual" ? srvRate : null),
      isCustom: Boolean(rawSrv.isCustom),
    };
    const draft = state.drafts.pricingSettings || null;
    const curMode = draft && draft.rateMode ? (draft.rateMode === "manual" ? "manual" : "cbr") : srv.rateMode;
    return {
      srv,
      cur: {
        discountPct: draft && draft.discountPct !== undefined ? draft.discountPct : formatRubInput(srv.discountPct || 0),
        rateMode: curMode,
        usdRubRate: draft && draft.usdRubRate !== undefined
          ? draft.usdRubRate
          : formatRubInput(curMode === "cbr" ? (srv.cbrUsdRubRate || srv.usdRubRate || defRate) : srv.usdRubRate),
      }
    };
  }

  function parsePricingSettingsNumbers(cur, fallbackRate, psSrv) {
    const discRaw = parseRubInput(cur && cur.discountPct, 95, true);
    const validDisc = Number.isFinite(discRaw) && discRaw >= 0 && discRaw <= 95;
    const discountPct = validDisc ? Math.round(discRaw * 10000) / 10000 : 0;
    const discountMultiplier = discountPct > 0 ? Math.round((1 / (1 - discountPct / 100)) * 10000) / 10000 : 1;
    const rateMode = (cur && cur.rateMode === "manual") ? "manual" : "cbr";
    const cbrOrDef = (psSrv && psSrv.cbrUsdRubRate > 0 ? psSrv.cbrUsdRubRate : null)
      || (psSrv && psSrv.usdRubRate > 0 ? psSrv.usdRubRate : null)
      || (Number(fallbackRate) > 0 ? Number(fallbackRate) : 95);
    const rateRaw = parseRubInput(cur && cur.usdRubRate, 500, false);
    const validManualRate = Number.isFinite(rateRaw) && rateRaw >= 10 && rateRaw <= 500;
    const usdRubRate = rateMode === "manual"
      ? (validManualRate ? Math.round(rateRaw * 10000) / 10000 : cbrOrDef)
      : Math.round(Number(cbrOrDef) * 10000) / 10000;
    return {
      discountPct,
      discountMultiplier,
      rateMode,
      usdRubRate,
      validDisc,
      validRate: rateMode === "cbr" ? true : validManualRate,
    };
  }

  function isPricingSettingsDirty(srv, cur) {
    if (!cur) return false;
    const discRaw = parseRubInput(cur.discountPct, 95, true);
    if (!Number.isFinite(discRaw) || discRaw < 0 || discRaw > 95) return true;
    const srvD = Math.round((Number((srv && srv.discountPct) || 0)) * 10000) / 10000;
    if (Math.abs(Math.round(discRaw * 10000) / 10000 - srvD) > 1e-6) return true;
    const srvMode = (srv && srv.rateMode === "manual") ? "manual" : "cbr";
    const curMode = (cur.rateMode === "manual") ? "manual" : "cbr";
    if (curMode !== srvMode) return true;
    if (curMode === "manual") {
      const rateRaw = parseRubInput(cur.usdRubRate, 500, false);
      if (!Number.isFinite(rateRaw) || rateRaw < 10 || rateRaw > 500) return true;
      const srvR = Math.round((Number((srv && srv.usdRubRate) || 95)) * 10000) / 10000;
      if (Math.abs(rateRaw - srvR) > 1e-6) return true;
    }
    return false;
  }

  function formatCbrPillText(psSrv) {
    if (psSrv && Number(psSrv.cbrUsdRubRate) > 0) {
      const dt = psSrv.cbrRateDate ? ` (${psSrv.cbrRateDate})` : "";
      return `ЦБ РФ: ${formatRubVal(psSrv.cbrUsdRubRate)} ₽/$${dt}`;
    }
    return `ЦБ РФ: резерв ${formatRubVal((psSrv && psSrv.defaultUsdRubRate) || 95)} ₽/$`;
  }

  function formatRateSourceText(psSrv, rateMode, usdRubRate) {
    const cbr = psSrv && Number(psSrv.cbrUsdRubRate) > 0 ? Number(psSrv.cbrUsdRubRate) : 0;
    const eff = Number(usdRubRate || (psSrv && psSrv.usdRubRate) || 0);
    if (cbr > 0 && (rateMode !== "manual" || Math.abs(eff - cbr) < 1e-4)) {
      return `ЦБ РФ${psSrv.cbrRateDate ? " · " + psSrv.cbrRateDate : ""}`;
    }
    if (rateMode === "manual") return "внутренний курс";
    return `резерв (${formatRubVal((psSrv && psSrv.defaultUsdRubRate) || 95)} ₽/$)`;
  }

  function formatRateHintText() {
    return "Курс конвертации цен API из $ в ₽";
  }

  function formatBaseNormHint(derived, pricingNums, isFreePlan) {
    if (isFreePlan) return "Бесплатный тариф";
    const rate = Number((pricingNums && pricingNums.usdRubRate) || 95);
    const baseUsd = rate > 0 ? Math.round((derived.baseNormRub / rate) * 100) / 100 : 0;
    if (pricingNums && pricingNums.discountPct > 0) {
      return `${formatUsdVal(baseUsd)}/нед · со скидкой ${formatRubVal(derived.discNormRub)} ₽ (${formatUsdVal(derived.discNormUsd)})`;
    }
    return `${formatUsdVal(baseUsd)}/нед`;
  }

  function buildMergedPlanLimitRow(item, draftsMap) {
    const d = (draftsMap && item && draftsMap[item.planId]) || null;
    const defBase = item.baseWeeklyNormRub != null
      ? item.baseWeeklyNormRub
      : Math.round(((Number(item.priceRub) || 0) / 4) * 100) / 100;
    const defW = item.weeklyUsagePct != null ? item.weeklyUsagePct : (item.planId === "free" ? 0 : 100);
    const def5 = item.window5hPct != null ? item.window5hPct : (item.has5hLimit ? 20 : 0);
    return {
      planId: item.planId,
      has5hLimit: d && d.has5hLimit !== undefined ? !!d.has5hLimit : !!item.has5hLimit,
      baseWeeklyNormRub: d && d.baseWeeklyNormRub !== undefined ? d.baseWeeklyNormRub : formatRubInput(defBase),
      weeklyUsagePct: d && d.weeklyUsagePct !== undefined ? d.weeklyUsagePct : formatRubInput(defW),
      window5hPct: d && d.window5hPct !== undefined ? d.window5hPct : formatRubInput(def5),
      usePercentMode: d && d.usePercentMode !== undefined ? !!d.usePercentMode : (item.usePercentMode !== false),
    };
  }

  function computePlanRowDerived(item, cur, pricingNums) {
    const priceRub = Number((item && item.priceRub) || 0);
    const fallbackBase = item && item.baseWeeklyNormRub != null
      ? Number(item.baseWeeklyNormRub) || 0
      : Math.round((priceRub / 4) * 100) / 100;
    const parsedBase = parseRubInput(cur && cur.baseWeeklyNormRub, 1_000_000, true);
    const baseNormRub = Number.isFinite(parsedBase)
      ? Math.round(parsedBase * 100) / 100
      : fallbackBase;
    const mult = Number((pricingNums && pricingNums.discountMultiplier) || 1);
    const rate = Number((pricingNums && pricingNums.usdRubRate) || 95);
    const discNormRub = Math.round(baseNormRub * mult * 100) / 100;
    const has5 = Boolean(cur && cur.has5hLimit);
    const wPct = parseRubInput(cur && cur.weeklyUsagePct, 500, true);
    const h5Pct = parseRubInput(cur && cur.window5hPct, 100, true);
    let limit7dRub = 0;
    let limit5hRub = 0;
    if (cur && cur.usePercentMode === false && item && item.limit7dRub != null) {
      limit7dRub = Number(item.limit7dRub) || 0;
      limit5hRub = has5 ? (Number(item.limit5hRub) || 0) : 0;
    } else {
      limit7dRub = (Number.isFinite(wPct) && discNormRub > 0)
        ? Math.round(discNormRub * (wPct / 100) * 100) / 100
        : 0;
      limit5hRub = (has5 && Number.isFinite(h5Pct) && limit7dRub > 0)
        ? Math.round(limit7dRub * (h5Pct / 100) * 100) / 100
        : 0;
    }
    return {
      baseNormRub,
      discNormRub,
      discNormUsd: rate > 0 ? Math.round((discNormRub / rate) * 100) / 100 : 0,
      limit7dRub,
      limit5hRub,
      limit7dUsd: rate > 0 ? Math.round((limit7dRub / rate) * 100) / 100 : 0,
      limit5hUsd: rate > 0 ? Math.round((limit5hRub / rate) * 100) / 100 : 0,
      wPct,
      h5Pct,
    };
  }

  function isPlanLimitDirty(item, cur) {
    if (!item || !cur) return false;
    const baseRub = parseRubInput(cur.baseWeeklyNormRub, 1_000_000, true);
    const srvBase = Math.round((Number(
      item.baseWeeklyNormRub != null
        ? item.baseWeeklyNormRub
        : Math.round(((Number(item.priceRub) || 0) / 4) * 100) / 100
    )) * 100) / 100;
    const wPct = parseRubInput(cur.weeklyUsagePct, 500, true);
    const h5Pct = parseRubInput(cur.window5hPct, 100, true);
    const srvW = Math.round((Number(item.weeklyUsagePct != null ? item.weeklyUsagePct : (item.planId === "free" ? 0 : 100))) * 100) / 100;
    const srv5 = item.has5hLimit ? Math.round((Number(item.window5hPct != null ? item.window5hPct : 20)) * 100) / 100 : 0;
    const cur5 = cur.has5hLimit ? (Number.isFinite(h5Pct) ? Math.round(h5Pct * 100) / 100 : NaN) : 0;
    return (
      Boolean(cur.has5hLimit) !== Boolean(item.has5hLimit)
      || !Number.isFinite(baseRub)
      || Math.abs(Math.round(baseRub * 100) / 100 - srvBase) > 1e-6
      || !Number.isFinite(wPct)
      || Math.abs(Math.round(wPct * 100) / 100 - srvW) > 1e-6
      || (cur.has5hLimit && !Number.isFinite(cur5))
      || Math.abs(cur5 - srv5) > 1e-6
    );
  }

  function formatUsdVal(v) {
    const num = Math.max(0, Math.round((Number(v) || 0) * 10000) / 10000);
    if (num <= 0) return "$0";
    const s = Number.isInteger(num) ? String(num) : String(num).replace(/(\.\d*?[1-9])0+$/, "$1").replace(/\.0+$/, "");
    return `$${s}`;
  }

  function formatLimitRubHint(rubVal, usdVal, enabled, benchBlended, benchName, isFreePlan) {
    if (!enabled) return "Без 5ч лимита";
    const rub = Number(rubVal);
    if (!Number.isFinite(rub) || rub <= 0) return isFreePlan ? "Безлимит ($0)" : "$0 (нет квоты)";
    const usdPrefix = `${formatUsdVal(usdVal)} → ${formatRubVal(rub)} ₽`;
    const rate = Number(benchBlended);
    if (!Number.isFinite(rate) || rate <= 0) return usdPrefix;
    const tok = Math.round((rub / rate) * 1_000_000);
    const label = String(benchName || "флагман").trim();
    return `${usdPrefix} (≈ ${fmtQuotaCap(tok)} смеш. ${label})`;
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
    const key = String(modelId || "").trim().toLowerCase();
    return items.find((it) => it && String(it.modelId || "").trim().toLowerCase() === key) || null;
  }

  function _serverModelUsdNum(item, fieldUsd, fieldRub, rate) {
    if (!item) return 0;
    if (item[fieldUsd] != null) return Math.max(0, Math.round((Number(item[fieldUsd]) || 0) * 10000) / 10000);
    const r = Number(rate) > 0 ? Number(rate) : 95;
    return Math.max(0, Math.round(((Number(item[fieldRub]) || 0) / r) * 10000) / 10000);
  }

  function buildMergedModelPriceRow(item, draftsMap, rate) {
    const mid = String((item && item.modelId) || "");
    const low = mid.trim().toLowerCase();
    const d = (draftsMap && item && (draftsMap[mid] || draftsMap[low])) || null;
    const effRate = Number(rate) > 0 ? Number(rate) : 95;
    return {
      modelId: item.modelId,
      inputUsd: d && d.inputUsd !== undefined ? d.inputUsd : formatRubInput(_serverModelUsdNum(item, "inputUsd", "inputRub", effRate)),
      cacheReadUsd: d && d.cacheReadUsd !== undefined ? d.cacheReadUsd : formatRubInput(_serverModelUsdNum(item, "cacheReadUsd", "cacheReadRub", effRate)),
      outputUsd: d && d.outputUsd !== undefined ? d.outputUsd : formatRubInput(_serverModelUsdNum(item, "outputUsd", "outputRub", effRate)),
    };
  }

  function isModelPriceDirty(item, cur, rate) {
    if (!item || !cur) return false;
    const inU = parseRubInput(cur.inputUsd, 5_000, false);
    const crU = parseRubInput(cur.cacheReadUsd, 5_000, false);
    const outU = parseRubInput(cur.outputUsd, 20_000, false);
    if (![inU, crU, outU].every((n) => Number.isFinite(n))) return true;
    const effRate = Number(rate) > 0 ? Number(rate) : 95;
    const sIn = _serverModelUsdNum(item, "inputUsd", "inputRub", effRate);
    const sCr = _serverModelUsdNum(item, "cacheReadUsd", "cacheReadRub", effRate);
    const sOut = _serverModelUsdNum(item, "outputUsd", "outputRub", effRate);
    return Math.abs(inU - sIn) > 1e-6 || Math.abs(crU - sCr) > 1e-6 || Math.abs(outU - sOut) > 1e-6;
  }

  function getProLimitsContext(state) {
    const d = (state && state.data && state.data.aiAnalytics) || null;
    const planItems = Array.isArray(d && d.planLimits) ? d.planLimits : [];
    const draftsMap = (state && state.drafts && state.drafts.planLimits) || {};
    const { srv: psSrv, cur: psCur } = ensurePricingSettingsDraft(state);
    const pricingNums = parsePricingSettingsNumbers(psCur, (psSrv && psSrv.usdRubRate) || (d && d.usdRubRate) || 95, psSrv);
    const usdRubRate = pricingNums.usdRubRate;
    const proItem = planItems.find((it) => it && it.planId === "pro") || null;
    let proLimit5hRub = 99.5;
    let proLimit7dRub = 497.5;
    if (proItem) {
      const merged = buildMergedPlanLimitRow(proItem, draftsMap);
      const derived = computePlanRowDerived(proItem, merged, pricingNums);
      proLimit5hRub = merged.has5hLimit ? derived.limit5hRub : 0;
      proLimit7dRub = derived.limit7dRub;
    }
    const priceItems = Array.isArray(d && d.modelPrices) ? d.modelPrices : [];
    const mpDrafts = (state && state.drafts && state.drafts.modelPrices) || {};
    const benchRow = pickBenchmarkModelRow(priceItems);
    let opusBlended = 0;
    let benchName = "";
    let benchModelId = "";
    if (benchRow) {
      benchModelId = String(benchRow.modelId || "");
      benchName = String(benchRow.name || benchRow.modelId || "");
      const mergedOp = buildMergedModelPriceRow(benchRow, mpDrafts, usdRubRate);
      const inU = parseRubInput(mergedOp.inputUsd, 5_000, false);
      const crU = parseRubInput(mergedOp.cacheReadUsd, 5_000, false);
      const outU = parseRubInput(mergedOp.outputUsd, 20_000, false);
      if (Number.isFinite(inU) && Number.isFinite(crU) && Number.isFinite(outU)) {
        const b = blendedRubPer1M(inU * usdRubRate, crU * usdRubRate, outU * usdRubRate);
        if (b > 0) opusBlended = b;
      }
    }
    return { proLimit5hRub, proLimit7dRub, opusBlended, benchName, benchModelId, pricingNums };
  }

  function formatProCapacityHint(inUsdVal, crUsdVal, outUsdVal, proLimit5hRub, proLimit7dRub, rate) {
    const inU = parseRubInput(inUsdVal, 5_000, false);
    const crU = parseRubInput(crUsdVal, 5_000, false);
    const outU = parseRubInput(outUsdVal, 20_000, false);
    if (![inU, crU, outU].every((n) => Number.isFinite(n))) return "Укажите цены в $ ≥ 0";
    if (inU <= 0 && crU <= 0 && outU <= 0) return "Безлимит ($0 · 0 ₽)";
    const effRate = Number(rate) > 0 ? Number(rate) : 95;
    const blended = blendedRubPer1M(inU * effRate, crU * effRate, outU * effRate);
    if (blended <= 0) return "Безлимит ($0 · 0 ₽)";
    const cap7 = proLimit7dRub > 0 ? Math.round((proLimit7dRub / blended) * 1_000_000) : 0;
    const cap5 = proLimit5hRub > 0 ? Math.round((proLimit5hRub / blended) * 1_000_000) : 0;
    const p7 = cap7 > 0 ? `${fmtQuotaCap(cap7)} / 7д` : "без 7д";
    const p5 = cap5 > 0 ? ` · ${fmtQuotaCap(cap5)} / 5ч` : "";
    return `${p7}${p5}`;
  }

  function renderPlanBudgetCellHTML(it, derived, has5) {
    if (it.planId === "free" && !(derived.limit7dRub > 0)) {
      return `<div><b>Безлимит ($0)</b></div><div class="small muted">бесплатные модели</div>`;
    }
    const line7 = `7д: <b>${esc(formatUsdVal(derived.limit7dUsd))}</b> <span class="muted">(${esc(formatRubVal(derived.limit7dRub))} ₽)</span>`;
    const line5 = has5
      ? `<div class="small muted num">5ч: ${esc(formatUsdVal(derived.limit5hUsd))} (${esc(formatRubVal(derived.limit5hRub))} ₽)</div>`
      : `<div class="small muted">5ч: без ограничения</div>`;
    return `<div class="num">${line7}</div>${line5}`;
  }

  function renderDiscountPreviewStripHTML(items, pricingNums, draftsMap) {
    const paid = (Array.isArray(items) ? items : []).filter((it) => it && Number(it.priceRub || 0) > 0);
    if (!paid.length) return "";
    const parts = paid.map((it) => {
      const cur = buildMergedPlanLimitRow(it, draftsMap);
      const derived = computePlanRowDerived(it, cur, pricingNums);
      return `<span class="num"><b>${esc(it.name || it.planId)}</b>: ${esc(formatUsdVal(derived.discNormUsd))}/нед (${esc(formatRubVal(derived.discNormRub))} ₽)</span>`;
    });
    return `<span class="small muted">100% недельная норма с учётом скидки:</span> ${parts.join('<span class="muted">·</span>')}`;
  }

  function formatModelPriceSubHint(usdVal, defUsdVal, rate) {
    const u = parseRubInput(usdVal, 20_000, false);
    if (!Number.isFinite(u)) return "Укажите цену в $";
    const effRate = Number(rate) > 0 ? Number(rate) : 95;
    const rub = Math.round(u * effRate * 100) / 100;
    return `→ ${formatRubVal(rub)} ₽ · умолч. ${formatUsdVal(defUsdVal)}`;
  }

  function renderLimitsSubtab(d, state) {
    const items = Array.isArray(d && d.planLimits) ? d.planLimits : [];
    const draftsMap = ensurePlanLimitDrafts(state);
    const anyCustom = items.some((it) => Boolean(it && it.isCustom));
    const priceItems = Array.isArray(d && d.modelPrices) ? d.modelPrices : [];
    const mpDrafts = ensureModelPriceDrafts(state);
    const anyCustomPrice = priceItems.some((it) => Boolean(it && it.isCustom));
    const { srv: psSrv, cur: psCur } = ensurePricingSettingsDraft(state);
    const psDirty = isPricingSettingsDirty(psSrv, psCur);
    const { proLimit5hRub, proLimit7dRub, opusBlended, benchName, benchModelId, pricingNums } = getProLimitsContext(state);
    const usdRubRate = pricingNums.usdRubRate;
    const rateSrcTxt = formatRateSourceText(psSrv, pricingNums.rateMode, usdRubRate);
    const rateHintTxt = formatRateHintText(psSrv, pricingNums);
    const cbrPillTxt = formatCbrPillText(psSrv);
    const opusSrv = (benchModelId && priceItems.find((it) => it && it.modelId === benchModelId)) || pickBenchmarkModelRow(priceItems);
    const opusMerged = opusSrv ? buildMergedModelPriceRow(opusSrv, mpDrafts, usdRubRate) : null;
    const opusInUsd = opusMerged ? parseRubInput(opusMerged.inputUsd, 5_000, false) : NaN;
    const opusCrUsd = opusMerged ? parseRubInput(opusMerged.cacheReadUsd, 5_000, false) : NaN;
    const opusOutUsd = opusMerged ? parseRubInput(opusMerged.outputUsd, 20_000, false) : NaN;
    const hasBenchPrices = Number.isFinite(opusInUsd) && Number.isFinite(opusCrUsd) && Number.isFinite(opusOutUsd) && opusSrv;
    const opusInRub = hasBenchPrices ? Math.round(opusInUsd * usdRubRate * 100) / 100 : 0;
    const opusCrRub = hasBenchPrices ? Math.round(opusCrUsd * usdRubRate * 100) / 100 : 0;
    const opusOutRub = hasBenchPrices ? Math.round(opusOutUsd * usdRubRate * 100) / 100 : 0;
    const formulaText = hasBenchPrices
      ? `Ориентир: ${benchName || opusSrv.name || opusSrv.modelId} (${formatUsdVal(opusInUsd)} / ${formatUsdVal(opusCrUsd)} / ${formatUsdVal(opusOutUsd)} за 1M → ${formatRubVal(opusInRub)} / ${formatRubVal(opusCrRub)} / ${formatRubVal(opusOutRub)} ₽) · расход на 100% сходится с аналитикой «По пользователям».`
      : "Эталонная платная модель не выбрана — тарифные лимиты считаются напрямую в долларах и рублях.";

    const headerCard = `<div class="adm-section-card adm-lim-head-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap;align-items:flex-start">
        <div class="stack" style="gap:6px;flex:1 1 440px">
          <h2 class="h3" style="margin:0">Лимиты тарифов по реальным ценам API</h2>
          <div class="small muted">Цены моделей задаются в долларах ($) по прайсу API и автоматически переводятся нашим внутренним конвертатором по официальному курсу ЦБ РФ. Скидка подписки увеличивает доступную норму API, а база и проценты по каждому тарифу задают лимит на 7 дней и 5 часов. Пользователи видят только проценты остатка и таймер сброса.</div>
        </div>
        <button type="button" class="btn ghost sm" data-a="adm-ai-plan-limit-reset-all"${anyCustom ? "" : " disabled"}>Сбросить все лимиты</button>
      </div>
      <div class="adm-lim-formula">
        <div><b>Формула расхода:</b> <span class="num">расход $ = ((input + cacheWrite × k) × вход + cacheRead × кэш + output × выход) / 1M</span> <span class="small muted">→ в ₽ по курсу <span id="adm-lim-formula-rate" class="num">${esc(formatRubVal(usdRubRate))}</span> ₽/$ (<span id="adm-lim-formula-src">${esc(rateSrcTxt)}</span>) · k = 1.25 для Claude, 1.0 для остальных</span></div>
        <div class="small muted" id="adm-lim-opus-formula">${esc(formulaText)}</div>
      </div>
    </div>`;

    const discountCard = `<div class="adm-section-card adm-lim-discount-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap;align-items:flex-start">
        <div class="stack" style="gap:4px;flex:1 1 420px">
          <div class="adm-plan-head">
            <h3 class="h4" style="margin:0">Уровень скидки подписки и курс ЦБ РФ</h3>
            <span class="adm-lim-mult-pill num" id="adm-lim-discount-mult">Множитель API: ×${esc(formatRubInput(pricingNums.discountMultiplier))}</span>
            ${psSrv.isCustom ? `<span class="adm-lim-custom-pill">Изменён</span>` : ""}
          </div>
          <div class="small muted">Скидка D% снижает себестоимость API для подписчика: <span class="num">доступная норма = база ÷ (1 − D%)</span>. Процент в таблице ниже ограничивает долю от этой нормы (напр. 80% оставляет 20% маржи).</div>
        </div>
        <div class="adm-tbl-actions">
          <button type="button" class="adm-tbl-btn is-subtle" data-a="adm-ai-pricing-refresh-cbr">Обновить курс ЦБ</button>
          <button type="button" id="adm-lim-pricing-save" class="adm-tbl-btn${psDirty ? " is-primary" : " is-subtle"}" data-a="adm-ai-pricing-save">Применить</button>
          ${(psSrv.isCustom || psDirty) ? `<button type="button" class="adm-tbl-btn is-ghost-quiet" data-a="adm-ai-pricing-reset">Сбросить</button>` : ""}
        </div>
      </div>
      <div class="adm-lim-discount-grid">
        <div class="adm-lim-field">
          <span class="small muted">Скидка подписки на API (%)</span>
          <div class="adm-lim-inp-wrap">
            <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" id="adm-lim-discount-inp" class="adm-lim-inp has-unit num" data-adm-input="ai-pricing-discount" value="${esc(psCur.discountPct)}" placeholder="0" aria-label="Уровень скидки подписки в процентах">
            <span class="adm-lim-unit" aria-hidden="true">%</span>
          </div>
          <div class="adm-lim-hint num">От 0 до 95%, можно дробное (напр. 78.231)</div>
        </div>
        <div class="adm-lim-field">
          <span class="small muted">Внутренний конвертатор USD → RUB (₽/$)</span>
          <div class="adm-lim-rate-row">
            <div class="adm-lim-inp-wrap">
              <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" id="adm-lim-rate-inp" class="adm-lim-inp has-unit num" data-adm-input="ai-pricing-rate" value="${esc(psCur.usdRubRate)}" aria-label="Курс доллара для внутреннего конвертатора в рублях">
              <span class="adm-lim-unit" aria-hidden="true">₽</span>
            </div>
            <span class="adm-lim-cbr-text num" id="adm-lim-cbr-inline">${esc(cbrPillTxt)}</span>
          </div>
          <div class="adm-lim-hint num" id="adm-lim-rate-hint">${esc(rateHintTxt)}</div>
        </div>
      </div>
      <div class="adm-lim-discount-preview" id="adm-lim-discount-preview">${renderDiscountPreviewStripHTML(items, pricingNums, draftsMap)}</div>
    </div>`;

    if (!items.length) {
      return `${headerCard}${discountCard}<div class="adm-empty"><b>Список тарифов пуст</b><span>Нажмите «Обновить», чтобы загрузить конфигурацию лимитов.</span></div>`;
    }

    const tableCard = `<div class="adm-table-card">
      <div class="adm-table-wrap">
        <table class="adm-users-table adm-limits-table">
          <thead>
            <tr>
              <th>Тариф</th>
              <th>100% база (₽/нед)</th>
              <th>5ч окно</th>
              <th>Лимит / 5ч (% от 7д)</th>
              <th>Лимит / 7д (% от нормы)</th>
              <th>Бюджет ($ → ₽)</th>
              <th class="adm-col-actions">Действия</th>
            </tr>
          </thead>
          <tbody>
            ${items.map((it) => {
              const pid = it.planId;
              const cur = buildMergedPlanLimitRow(it, draftsMap);
              const derived = computePlanRowDerived(it, cur, pricingNums);
              const dirty = isPlanLimitDirty(it, cur);
              const isFree = pid === "free" && !(derived.baseNormRub > 0);
              const defBaseRub = it.defaultBaseWeeklyNormRub != null
                ? Number(it.defaultBaseWeeklyNormRub) || 0
                : Math.round(((Number(it.priceRub) || 0) / 4) * 100) / 100;
              const baseHint = formatBaseNormHint(derived, pricingNums, isFree);
              const hint5 = formatLimitRubHint(derived.limit5hRub, derived.limit5hUsd, cur.has5hLimit, opusBlended, benchName, isFree);
              const hint7 = formatLimitRubHint(derived.limit7dRub, derived.limit7dUsd, true, opusBlended, benchName, isFree);
              const catalogItems = Array.isArray(d && d.modelCatalog) ? d.modelCatalog : [];
              const freeModelsList = catalogItems.filter((m) => m && m.enabled !== false && m.requiredPlan === "free");
              const freeTitle = freeModelsList.length
                ? freeModelsList.slice(0, 2).map((m) => m.name || m.id).join(", ")
                : "Бесплатные модели";
              const subPlanLine = isFree
                ? `${freeTitle} · безлимит`
                : `умолч. база: ${formatRubVal(defBaseRub)} ₽/нед`;
              return `<tr>
                <td class="adm-cell-primary" data-label="Тариф">
                  <div class="adm-lim-plan-cell">
                    <div class="adm-plan-head">
                      <span class="adm-plan-pill is-${esc(pid)}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(it.name)}</span>
                      <span class="adm-id-inline num">${esc(it.quotaMultiplier || "1×")}</span>
                      ${it.isCustom ? `<span class="adm-lim-custom-pill">Изменён</span>` : ""}
                    </div>
                    <div class="small muted num">${esc(it.priceFormatted || "0 ₽")} · ${esc(subPlanLine)}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="100% база (₽/нед)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-plan-limit-base" data-id="${esc(pid)}" value="${esc(cur.baseWeeklyNormRub)}"${isFree ? " disabled" : ""} aria-label="100% недельная база в рублях для ${esc(it.name)}">
                      <span class="adm-lim-unit" aria-hidden="true">₽</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-lim-base-hint-${esc(pid)}">${esc(baseHint)}</div>
                  </div>
                </td>
                <td data-label="5ч окно">
                  <label class="adm-lim-check" title="Включить скользящее 5-часовое окно">
                    <input type="checkbox" data-adm-change="ai-plan-limit-has5h" data-id="${esc(pid)}"${cur.has5hLimit ? " checked" : ""}>
                    <span>${cur.has5hLimit ? "Вкл." : "Выкл."}</span>
                  </label>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Лимит / 5ч (% от 7д)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-plan-limit-pct5" data-id="${esc(pid)}" value="${esc(cur.window5hPct)}"${cur.has5hLimit ? "" : " disabled"} aria-label="Процент 5-часового окна от недельного лимита для ${esc(it.name)}">
                      <span class="adm-lim-unit" aria-hidden="true">%</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-lim-hint-rub5-${esc(pid)}">${esc(hint5)}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Лимит / 7д (% от нормы)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-plan-limit-pct7" data-id="${esc(pid)}" value="${esc(cur.weeklyUsagePct)}"${isFree ? " disabled" : ""} aria-label="Процент от недельной нормы для ${esc(it.name)}">
                      <span class="adm-lim-unit" aria-hidden="true">%</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-lim-hint-rub7-${esc(pid)}">${esc(hint7)}</div>
                  </div>
                </td>
                <td data-label="Бюджет ($ → ₽)">
                  <div class="adm-lim-budget-cell" id="adm-lim-budget-${esc(pid)}">${renderPlanBudgetCellHTML(it, derived, cur.has5hLimit)}</div>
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
          <h3 class="h4" style="margin:0">Реальный прайс API по моделям ($ за 1M токенов)</h3>
          <div class="small muted">Цены задаются в долларах ($) по прайсу API, а наш внутренний конвертатор переводит их в ₽ по курсу <span id="adm-mp-rate-lbl" class="num">${esc(formatRubVal(usdRubRate))}</span> ₽/$ (<span id="adm-mp-rate-src">${esc(rateSrcTxt)}</span>). Столбец «Запас на «Про»» показывает ориентировочный объём при миксе 80% input / 20% output.</div>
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
              <th>Вход ($/1M)</th>
              <th>Кэш ($/1M)</th>
              <th>Выход ($/1M)</th>
              <th>Запас на «Про»</th>
              <th class="adm-col-actions">Действия</th>
            </tr>
          </thead>
          <tbody>
            ${priceItems.map((mp) => {
              const mid = mp.modelId;
              const safeId = safeModelDomId(mid);
              const curP = buildMergedModelPriceRow(mp, mpDrafts, usdRubRate);
              const dirty = isModelPriceDirty(mp, curP, usdRubRate);
              const capHint = formatProCapacityHint(curP.inputUsd, curP.cacheReadUsd, curP.outputUsd, proLimit5hRub, proLimit7dRub, usdRubRate);
              const reqPid = mp.requiredPlan || "start";
              const defInU = mp.defaultInputUsd != null ? mp.defaultInputUsd : _serverModelUsdNum(mp, "defaultInputUsd", "defaultInputRub", usdRubRate);
              const defCrU = mp.defaultCacheReadUsd != null ? mp.defaultCacheReadUsd : _serverModelUsdNum(mp, "defaultCacheReadUsd", "defaultCacheReadRub", usdRubRate);
              const defOutU = mp.defaultOutputUsd != null ? mp.defaultOutputUsd : _serverModelUsdNum(mp, "defaultOutputUsd", "defaultOutputRub", usdRubRate);
              const inSub = formatModelPriceSubHint(curP.inputUsd, defInU, usdRubRate);
              const crSub = formatModelPriceSubHint(curP.cacheReadUsd, defCrU, usdRubRate);
              const outSub = formatModelPriceSubHint(curP.outputUsd, defOutU, usdRubRate);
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
                <td class="adm-cell-block adm-cell-input" data-label="Вход ($/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-in" data-id="${esc(mid)}" value="${esc(curP.inputUsd)}" aria-label="Цена входа за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">$</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-mp-sub-in-${esc(safeId)}">${esc(inSub)}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Кэш ($/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-cache" data-id="${esc(mid)}" value="${esc(curP.cacheReadUsd)}" aria-label="Цена чтения кэша за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">$</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-mp-sub-cr-${esc(safeId)}">${esc(crSub)}</div>
                  </div>
                </td>
                <td class="adm-cell-block adm-cell-input" data-label="Выход ($/1M)">
                  <div class="adm-lim-field">
                    <div class="adm-lim-inp-wrap is-price">
                      <input type="text" inputmode="decimal" autocomplete="off" spellcheck="false" class="adm-lim-inp has-unit num" data-adm-input="ai-model-price-out" data-id="${esc(mid)}" value="${esc(curP.outputUsd)}" aria-label="Цена выхода за 1M для ${esc(mp.name || mid)}">
                      <span class="adm-lim-unit" aria-hidden="true">$</span>
                    </div>
                    <div class="adm-lim-hint num" id="adm-mp-sub-out-${esc(safeId)}">${esc(outSub)}</div>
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

    const catalogModels = Array.isArray(d && d.modelCatalog) ? d.modelCatalog : [];
    const activeFreeModels = catalogModels.filter((m) => m && m.enabled !== false && m.requiredPlan === "free");
    const freeSummaryTxt = activeFreeModels.length
      ? `Открыты бесплатные модели: <b>${esc(activeFreeModels.map((m) => m.name || m.id).join(", "))}</b> — не расходуют внутренний бюджет платных тарифов.`
      : "Открыты бесплатные модели каталога ($0/1M) — не расходуют внутренний бюджет платных тарифов.";
    const activePaidPrices = priceItems.filter((p) => p && p.enabled !== false && (Number(p.outputUsd) > 0 || Number(p.outputRub) > 0));
    const sampleModels = (opusSrv ? [opusSrv, ...activePaidPrices.filter((p) => p.modelId !== opusSrv.modelId)] : activePaidPrices).slice(0, 3);
    const formatPlanSample = (lim7dRub) => {
      if (!sampleModels.length || !(lim7dRub > 0)) {
        return `Бюджет ${formatRubVal(lim7dRub)} ₽ за 7д для активных моделей каталога.`;
      }
      const chunks = sampleModels.map((mp) => {
        const merged = buildMergedModelPriceRow(mp, mpDrafts, usdRubRate);
        const inU = parseRubInput(merged.inputUsd, 5_000, false);
        const crU = parseRubInput(merged.cacheReadUsd, 5_000, false);
        const outU = parseRubInput(merged.outputUsd, 20_000, false);
        const b = blendedRubPer1M(inU * usdRubRate, crU * usdRubRate, outU * usdRubRate);
        if (!(b > 0)) return "";
        return `~${fmtQuotaCap(Math.round((lim7dRub / b) * 1_000_000))} смеш. <b>${esc(mp.name || mp.modelId)}</b>`;
      }).filter(Boolean);
      return chunks.length ? `Например: ${chunks.join(", ")} за 7д без учёта кэша.` : `Бюджет ${formatRubVal(lim7dRub)} ₽ за 7д.`;
    };

    const benchCard = `<div class="adm-section-card adm-lim-bench-card">
      <div class="row between" style="gap:8px;flex-wrap:wrap">
        <h3 class="h4" style="margin:0">Ориентиры по недельному бюджету тарифов</h3>
        <span class="small muted">${benchName ? `Реальная экономика API · скидка ${esc(formatRubInput(pricingNums.discountPct))}% (×${esc(formatRubInput(pricingNums.discountMultiplier))}) · «${esc(benchName)}»` : "Реальная экономика API под актуальный каталог моделей"}</span>
      </div>
      <div class="adm-lim-bench-grid">
        ${items.map((it) => {
          const cur = buildMergedPlanLimitRow(it, draftsMap);
          const derived = computePlanRowDerived(it, cur, pricingNums);
          const has5 = cur.has5hLimit && derived.limit5hRub > 0;
          const topBadge = (it.planId === "free" && !(derived.limit7dRub > 0))
            ? "Безлимит ($0)"
            : `${has5 ? `${formatUsdVal(derived.limit5hUsd)} / 5ч` : "Без 5ч"} · ${formatUsdVal(derived.limit7dUsd)} / 7д (${formatRubVal(derived.limit7dRub)} ₽)`;
          const descHtml = (it.planId === "free" && !(derived.limit7dRub > 0)) ? freeSummaryTxt : formatPlanSample(derived.limit7dRub);
          return `<div class="adm-lim-bench-item">
            <div class="adm-lim-bench-top"><b>${esc(it.name || it.planId)} · ${esc(it.priceFormatted || "0 ₽")}${it.quotaMultiplier && derived.limit7dRub > 0 ? ` (${esc(it.quotaMultiplier)})` : ""}</b><span class="num muted">${esc(topBadge)}</span></div>
            <div class="small muted">${descHtml}</div>
          </div>`;
        }).join("")}
      </div>
    </div>`;

    return `${headerCard}${discountCard}${tableCard}${pricesCard}${benchCard}`;
  }

  function modelRowMatchesFilters(m, mc) {
    if (!m) return false;
    const pFilter = String((mc && mc.providerFilter) || "all").toLowerCase();
    const sFilter = String((mc && mc.statusFilter) || "all").toLowerCase();
    const q = String((mc && mc.searchQ) || "").trim().toLowerCase();
    const mProv = normalizeProviderKeyClient(m.provider, m.id);
    if (pFilter !== "all" && mProv !== pFilter) return false;
    if (sFilter === "enabled" && m.enabled === false) return false;
    if (sFilter === "disabled" && m.enabled !== false) return false;
    if (q) {
      const hay = `${m.id || ""} ${m.name || ""} ${m.apiModel || ""} ${m.provider || ""} ${m.providerLabel || ""} ${m.sub || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  }

  function renderModelsTableRowsHTML(items, mc, defaultModelId, keysByModel) {
    const filtered = (Array.isArray(items) ? items : []).filter((m) => modelRowMatchesFilters(m, mc));
    if (!filtered.length) {
      return `<tr><td colspan="7"><div class="small muted" style="padding:12px 4px;text-align:center">По текущим фильтрам моделей нет. Попробуйте сбросить поиск или добавить новую модель выше.</div></td></tr>`;
    }
    return filtered.map((m) => {
      const isEnabled = m.enabled !== false;
      const isDef = Boolean(m.isDefault || (defaultModelId && m.id === defaultModelId));
      const provKey = normalizeProviderKeyClient(m.provider, m.id);
      const provMeta = MODEL_PROVIDER_META[provKey] || MODEL_PROVIDER_META.custom;
      const tone = m.tone || provMeta.tone;
      const thinkList = Array.isArray(m.thinkingLevels) ? m.thinkingLevels : [];
      const ctxVal = Number(m.contextWindow) || 128000;
      const ctxStr = ctxVal >= 1000000 ? `${(ctxVal / 1000000).toFixed(1).replace(/\.0$/, "")}M` : `${Math.round(ctxVal / 1000)}K`;
      const idLow = String(m.id || "").trim().toLowerCase();
      const apiLow = String(m.apiModel || "").trim().toLowerCase();
      const kInfo = (keysByModel && ((idLow && keysByModel[idLow]) || (apiLow && keysByModel[apiLow]))) || null;
      const keysText = kInfo
        ? `${Number(kInfo.availableKeys || 0)}/${Number(kInfo.totalKeys || 0)} кл.`
        : (m.baseUrl ? "Свой URL" : (m.viaGateway ? "Шлюз New-API" : "По ключам"));
      const canDeleteModel = !m.builtIn && Number(m.channelCount || 0) === 0 && Number(m.vaultKeyCount || 0) === 0 && m.source === "admin";
      const srcLabel = m.source === "admin" ? "Админка" : (m.source === "new_api" ? "New-API" : (m.source === "vault" ? "Ключи" : (m.source === "gateway" ? "New-API" : ".env")));
      const curPlan = String(m.requiredPlan || "start").toLowerCase();
      return `<tr class="${isEnabled ? "" : "is-row-muted"}">
        <td class="adm-cell-primary" data-label="Модель">
          <div class="adm-ai-model-cell">
            <span class="adm-ai-dot" style="background:${toneColorHex(tone)}"></span>
            <div>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                <b>${esc(m.name || m.id)}</b>
                ${isDef ? `<span class="adm-ai-badge is-good">По умолч.</span>` : ""}
                ${m.recommended ? `<span class="adm-ai-badge is-accent">Рекомендуем</span>` : ""}
                <span class="adm-ai-src-pill">${esc(srcLabel)}</span>
              </div>
              <div class="small muted"><code>${esc(m.id)}</code>${m.apiModel && m.apiModel !== m.id ? ` → <code>${esc(m.apiModel)}</code>` : ""}${m.sub ? ` · ${esc(m.sub)}` : ""}</div>
            </div>
          </div>
        </td>
        <td data-label="Провайдер"><span class="small">${esc(m.providerLabel || provMeta.short)}</span></td>
        <td data-label="Возможности">
          <div class="small">${thinkList.length ? `Размышления: ${esc(thinkList.join(", "))}` : "Быстрый ответ"}</div>
          <div class="small muted num">Контекст ${esc(ctxStr)}${m.defaultEffort ? ` · ${esc(m.defaultEffort)}` : ""}</div>
        </td>
        <td data-label="Тариф">
          <select class="adm-tbl-select" data-adm-change="ai-model-plan" data-id="${esc(m.id)}" aria-label="Тариф модели ${esc(m.name || m.id)}">
            <option value="free"${curPlan === "free" ? " selected" : ""}>Бесплатный</option>
            <option value="start"${curPlan === "start" ? " selected" : ""}>Старт</option>
            <option value="pro"${curPlan === "pro" ? " selected" : ""}>Про</option>
            <option value="ultra"${curPlan === "ultra" ? " selected" : ""}>Максимум</option>
          </select>
        </td>
        <td data-label="Маршрут"><span class="small muted num">${esc(keysText)}</span></td>
        <td data-label="Статус">
          <button type="button" class="adm-ai-status-btn ${isEnabled ? "is-on" : "is-off"}" data-a="adm-ai-model-toggle" data-id="${esc(m.id)}" data-enabled="${isEnabled ? "0" : "1"}">${isEnabled ? "Вкл." : "Скрыта"}</button>
        </td>
        <td class="adm-col-actions" data-label="Действия">
          <div class="adm-ai-row-actions">
            ${(!isDef && isEnabled) ? `<button type="button" class="btn ghost sm" data-a="adm-ai-model-default" data-id="${esc(m.id)}" title="Назначить моделью по умолчанию">★ По умолч.</button>` : ""}
            <button type="button" class="btn ghost sm" data-a="adm-ai-model-edit" data-id="${esc(m.id)}">Изм.</button>
            <button type="button" class="btn ghost sm" data-a="adm-ai-model-delete" data-id="${esc(m.id)}">${canDeleteModel ? "Удалить" : "Скрыть"}</button>
          </div>
        </td>
      </tr>`;
    }).join("");
  }

  function renderModelsSubtab(d, state) {
    const mc = ensureModelCatalogState(state);
    const f = mc.form || emptyModelFormState();
    const items = Array.isArray(d && d.modelCatalog) ? d.modelCatalog : [];
    const defId = String((d && d.defaultModelId) || "");
    const enabledCount = items.filter((m) => m && m.enabled !== false).length;
    const defObj = items.find((m) => m && (m.isDefault || (defId && m.id === defId))) || null;
    const keysByModel = buildKeysByModelMap(d);

    const provCounts = {};
    items.forEach((m) => {
      if (!m) return;
      const pk = normalizeProviderKeyClient(m.provider, m.id);
      provCounts[pk] = (provCounts[pk] || 0) + 1;
    });
    const provKeys = Object.keys(provCounts);

    const headCard = `<div class="adm-section-card adm-ai-vault-card" id="adm-ai-model-form-card">
      <div class="row between" style="gap:12px;flex-wrap:wrap;align-items:flex-start">
        <div class="stack" style="gap:4px;flex:1 1 440px">
          <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
            <h2 class="h3" style="margin:0">${f.editingId ? `Редактирование модели: ${esc(f.editingId)}` : "Добавить модель ИИ"}</h2>
            <span class="adm-ai-badge is-good num">Активных: ${enabledCount} / ${items.length}</span>
            ${defObj ? `<span class="adm-ai-badge is-accent">По умолч.: ${esc(defObj.name || defObj.id)}</span>` : ""}
          </div>
          <div class="small muted">Поддерживаются Claude, Gemini, ChatGPT, DeepSeek, GigaChat и OpenRouter-модели со слэшем. Изменения сразу подхватываются чатом, подписками и бэкендом без рестарта.</div>
        </div>
        <div class="row" style="gap:8px;flex-wrap:wrap">
          ${f.editingId ? `<button type="button" class="btn ghost sm" data-a="adm-ai-model-edit-cancel">Отменить редактирование</button>` : ""}
          <button type="button" class="btn ghost sm" data-a="adm-ai-models-sync"${mc.busy ? " disabled" : ""}>Синхронизировать с New-API и ключами</button>
        </div>
      </div>

      <form class="adm-ai-vault-form" data-f="adm-ai-model-save">
        <div class="adm-ai-vault-opts">
          <div class="field">
            <label for="adm-ai-model-id-inp">ID модели (уникальный идентификатор) *</label>
            <input id="adm-ai-model-id-inp" class="input" type="text" name="modelId" data-adm-input="ai-model-id-inp" value="${esc(f.modelId || "")}"${f.editingId ? " readonly" : ""} placeholder="Например claude-opus-4-6 или gemini-2.5-pro" required>
          </div>
          <div class="field">
            <label for="adm-ai-model-name-inp">Название для интерфейса</label>
            <input id="adm-ai-model-name-inp" class="input" type="text" name="name" data-adm-input="ai-model-form-name" value="${esc(f.name || "")}" placeholder="Автоматически из ID (если пусто)">
          </div>
          <div class="field">
            <label for="adm-ai-model-plan-sel">Минимальный тариф</label>
            <select id="adm-ai-model-plan-sel" class="adm-inline-select" style="width:100%" name="requiredPlan" data-adm-change="ai-model-form-plan">
              <option value=""${!f.requiredPlan ? " selected" : ""}>Автоопределение по ID</option>
              <option value="free"${f.requiredPlan === "free" ? " selected" : ""}>Бесплатный (free)</option>
              <option value="start"${f.requiredPlan === "start" ? " selected" : ""}>Старт (start)</option>
              <option value="pro"${f.requiredPlan === "pro" ? " selected" : ""}>Про (pro)</option>
              <option value="ultra"${f.requiredPlan === "ultra" ? " selected" : ""}>Максимум (ultra)</option>
            </select>
          </div>
        </div>

        <div id="adm-ai-model-live-preview" class="adm-ai-preview-line">${renderModelFormPreviewHTML(f)}</div>

        <details class="adm-ai-advanced-details"${f.editingId ? " open" : ""}>
          <summary class="small" style="cursor:pointer;font-weight:600">Расширенные параметры маршрута и отображения</summary>
          <div class="adm-ai-vault-opts" style="margin-top:10px">
            <div class="field">
              <label for="adm-ai-model-api-inp">API Model ID (для провайдера / New-API)</label>
              <input id="adm-ai-model-api-inp" class="input" type="text" name="apiModel" data-adm-input="ai-model-form-api" value="${esc(f.apiModel || "")}" placeholder="По умолчанию совпадает с ID модели">
            </div>
            <div class="field">
              <label for="adm-ai-model-prov-sel">Провайдер</label>
              <select id="adm-ai-model-prov-sel" class="adm-inline-select" style="width:100%" name="provider" data-adm-change="ai-model-form-provider">
                <option value=""${!f.provider ? " selected" : ""}>Автоопределение</option>
                ${Object.entries(MODEL_PROVIDER_META).map(([k, info]) => `<option value="${esc(k)}"${f.provider === k ? " selected" : ""}>${esc(info.label)}</option>`).join("")}
              </select>
            </div>
            <div class="field">
              <label for="adm-ai-model-tone-sel">Цвет точки (tone)</label>
              <select id="adm-ai-model-tone-sel" class="adm-inline-select" style="width:100%" name="tone" data-adm-change="ai-model-form-tone">
                <option value=""${!f.tone ? " selected" : ""}>Авто (по провайдеру)</option>
                <option value="amber"${f.tone === "amber" ? " selected" : ""}>Янтарный (Claude)</option>
                <option value="violet"${f.tone === "violet" ? " selected" : ""}>Фиолетовый (Gemini)</option>
                <option value="blue"${f.tone === "blue" ? " selected" : ""}>Синий (OpenAI)</option>
                <option value="emerald"${f.tone === "emerald" ? " selected" : ""}>Изумрудный (DeepSeek / GigaChat)</option>
                <option value="rose"${f.tone === "rose" ? " selected" : ""}>Розовый (Флагман)</option>
                <option value="slate"${f.tone === "slate" ? " selected" : ""}>Нейтральный (Slate)</option>
              </select>
            </div>
            <div class="field">
              <label for="adm-ai-model-sub-inp">Подпись (sub)</label>
              <input id="adm-ai-model-sub-inp" class="input" type="text" name="sub" data-adm-input="ai-model-form-sub" value="${esc(f.sub || "")}" placeholder="Например Flagship или Thinking">
            </div>
            <div class="field">
              <label for="adm-ai-model-badge-inp">Бейдж</label>
              <input id="adm-ai-model-badge-inp" class="input" type="text" name="badge" data-adm-input="ai-model-form-badge" value="${esc(f.badge || "")}" placeholder="New / Бесплатно / Про">
            </div>
            <div class="field">
              <label for="adm-ai-model-think-inp">Уровни размышления (через запятую)</label>
              <input id="adm-ai-model-think-inp" class="input" type="text" name="thinkingCsv" data-adm-input="ai-model-form-thinking" value="${esc(f.thinkingCsv || "")}" placeholder="Low, Medium, High, XHigh">
            </div>
            <div class="field">
              <label for="adm-ai-model-eff-inp">Уровень по умолчанию</label>
              <input id="adm-ai-model-eff-inp" class="input" type="text" name="defaultEffort" data-adm-input="ai-model-form-effort" value="${esc(f.defaultEffort || "")}" placeholder="Medium или High">
            </div>
            <div class="field">
              <label for="adm-ai-model-ctx-inp">Окно контекста (токенов)</label>
              <input id="adm-ai-model-ctx-inp" class="input num" type="number" min="0" max="10000000" name="contextWindow" data-adm-input="ai-model-form-ctx" value="${esc(f.contextWindow || "")}" placeholder="Например 200000">
            </div>
            <div class="field">
              <label for="adm-ai-model-base-inp">Base URL шлюза / API (опционально)</label>
              <input id="adm-ai-model-base-inp" class="input" type="text" name="baseUrl" data-adm-input="ai-model-form-base" value="${esc(f.baseUrl || "")}" placeholder="Если пусто — через New-API / пул ключей">
            </div>
          </div>
          <div class="row" style="gap:16px;flex-wrap:wrap;margin-top:10px">
            <label class="adm-ai-check"><input type="checkbox" name="enabled" data-adm-change="ai-model-form-enabled"${f.enabled !== false ? " checked" : ""}><span>Показывать пользователям</span></label>
            <label class="adm-ai-check"><input type="checkbox" name="recommended" data-adm-change="ai-model-form-rec"${f.recommended ? " checked" : ""}><span>Пометить «Рекомендуем»</span></label>
            <label class="adm-ai-check"><input type="checkbox" name="isDefault" data-adm-change="ai-model-form-default"${f.isDefault ? " checked" : ""}><span>Модель по умолчанию</span></label>
          </div>
        </details>

        <div class="adm-ai-vault-foot">
          <span class="small muted">Переключение или скрытие не ломает старые чаты — если модель убрать, чат автоматически переключится на ближайшую доступную.</span>
          <button type="submit" class="btn sm"${mc.busy ? " disabled" : ""}>${mc.busy ? "Сохранение…" : (f.editingId ? "Сохранить изменения" : "+ Добавить модель в каталог")}</button>
        </div>
      </form>
    </div>`;

    const visibleCount = items.filter((m) => modelRowMatchesFilters(m, mc)).length;
    const listCard = `<div class="adm-section-card">
      <div class="row between" style="gap:10px;flex-wrap:wrap;margin-bottom:10px">
        <div class="adm-filter-pills" role="group" aria-label="Фильтр по провайдеру">
          <button type="button" class="adm-filter-btn" data-a="adm-ai-models-provider" data-v="all" aria-pressed="${mc.providerFilter === "all" ? "true" : "false"}">Все <span class="num muted">(${items.length})</span></button>
          ${provKeys.map((pk) => {
            const pInfo = MODEL_PROVIDER_META[pk] || MODEL_PROVIDER_META.custom;
            return `<button type="button" class="adm-filter-btn" data-a="adm-ai-models-provider" data-v="${esc(pk)}" aria-pressed="${mc.providerFilter === pk ? "true" : "false"}">${esc(pInfo.short)} <span class="num muted">(${provCounts[pk]})</span></button>`;
          }).join("")}
        </div>
        <div class="row" style="gap:8px;flex-wrap:wrap">
          <div class="adm-filter-pills" role="group" aria-label="Фильтр по статусу">
            ${[["all", "Все"], ["enabled", "Активные"], ["disabled", "Скрытые"]].map(([sv, sl]) => `<button type="button" class="adm-filter-btn" data-a="adm-ai-models-status" data-v="${sv}" aria-pressed="${mc.statusFilter === sv ? "true" : "false"}">${sl}</button>`).join("")}
          </div>
          <span id="adm-ai-models-count" class="small muted num">Показано: ${visibleCount} из ${items.length}</span>
        </div>
      </div>

      <div class="adm-toolbar" style="margin-bottom:10px">
        <input id="adm-ai-models-search" type="search" class="adm-search-inp" data-adm-input="ai-models-search" value="${esc(mc.searchQ || "")}" placeholder="Поиск модели по ID, названию, API-идентификатору или провайдеру…" aria-label="Поиск по каталогу моделей">
      </div>

      <div class="adm-table-wrap">
        <table class="adm-users-table">
          <thead>
            <tr>
              <th>Модель</th>
              <th>Провайдер</th>
              <th>Возможности</th>
              <th>Тариф</th>
              <th>Маршрут</th>
              <th>Статус</th>
              <th class="adm-col-actions">Действия</th>
            </tr>
          </thead>
          <tbody id="adm-ai-models-tbody">
            ${renderModelsTableRowsHTML(items, mc, defId, keysByModel)}
          </tbody>
        </table>
      </div>
    </div>`;

    return `${headCard}${listCard}`;
  }

  function render(opts) {
    const state = opts.state;
    const head = opts.sectionHeaderHTML("Администрирование · Оркестратор", "Аналитика ИИ и API-ключи", "admin-ai");
    const tabs = opts.subTabsHTML("admin-ai", [
      ["calls", "Аналитика вызовов"],
      ["models", "Каталог моделей"],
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
    const curModIsArchived = Boolean(curMod && curMod !== "all" && !availModels.includes(curMod));
    const sub = (state.subTabs && state.subTabs["admin-ai"]) || "calls";

    const psHead = (d && d.pricingSettings) || null;
    const cbrBadgeVal = psHead && Number(psHead.cbrUsdRubRate) > 0
      ? psHead.cbrUsdRubRate
      : (d && d.usdRubRate ? d.usdRubRate : null);
    const cbrBadgeDate = psHead && psHead.cbrRateDate ? ` · ${psHead.cbrRateDate}` : "";
    const cbrBadgePrefix = psHead && psHead.rateMode === "manual" && cbrBadgeVal
      ? `Курс ${formatRubVal(psHead.usdRubRate || cbrBadgeVal)} (ЦБ ${formatRubVal(cbrBadgeVal)})`
      : (cbrBadgeVal ? `ЦБ РФ: ${formatRubVal(cbrBadgeVal)} ₽/$${cbrBadgeDate}` : "");
    const cbrChipHTML = cbrBadgePrefix
      ? `<button type="button" class="adm-cbr-chip num" data-a="adm-subtab" data-tab="admin-ai" data-v="limits" title="Официальный курс ЦБ РФ · открыть настройки конвертатора">${esc(cbrBadgePrefix)}</button>`
      : "";

    const controlsHTML = (sub === "limits" || sub === "models") ? "" : `<div class="adm-ai-toolbar">
      <div class="adm-filter-pills" role="group" aria-label="Период анализа">
        ${[["24h", "24 ч"], ["7d", "7 дн"], ["30d", "30 дн"], ["all", "Всё время"]].map(([id, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-ai-window" data-v="${id}" aria-pressed="${curWin === id ? "true" : "false"}">${lbl}</button>`).join("")}
      </div>
      <div class="adm-ai-toolbar-right">
        ${cbrChipHTML}
        <select class="adm-inline-select" data-adm-change="ai-model" data-id="global" aria-label="Фильтр по модели">
          <option value="all"${curMod === "all" ? " selected" : ""}>Все модели</option>
          ${availModels.map((m) => `<option value="${esc(m)}"${curMod === m ? " selected" : ""}>${esc(m)}</option>`).join("")}
          ${curModIsArchived ? `<option value="${esc(curMod)}" selected>${esc(curMod)} (архив)</option>` : ""}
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

    if (sub === "models") {
      return `<div class="${wrapCls}">${head}${tabs}${renderModelsSubtab(d, state)}</div>`;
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

    // Живые SLA / TTFT / резервирование маршрутов
    const red = s.redundancy || sk.redundancy || {};
    const redModels = Number(red.redundantModels) || 0;
    const redTotal = Number(red.modelsTotal) || 0;
    const singleRouteCnt = Number(red.singleRouteModels) || 0;
    const zeroRouteCnt = Number(red.zeroRouteModels) || 0;
    const cancelledCalls = Number(s.cancelledCalls) || 0;
    const availPctRaw = s.availabilityPct != null ? s.availabilityPct : s.successRatePct;
    const slaValText = availPctRaw != null ? `${Number(availPctRaw).toFixed(2)}%` : "—";
    const slaCls = availPctRaw == null ? "is-muted" : (availPctRaw >= 99 ? "is-good" : (availPctRaw >= 95 ? "is-warn" : "is-bad"));
    const ttftSamples = Number(s.ttftSamples) || 0;
    const ttftVal = Number(s.p50TtftSec || s.avgTtftSec || 0);
    const ttftValText = ttftSamples > 0 && ttftVal > 0 ? `${ttftVal.toFixed(2)}s` : "—";
    const ttftP95Sec = Number(s.p95TtftSec || 0);
    const slowThrSec = Number(s.slowTtftThresholdSec || 5.0);
    const slowDemotions = Number(s.slowDemotionsTotal) || 0;
    const demotedCnt = Number(s.demotedRoutesCount) || 0;
    const redBadge = redTotal > 0 ? `Резерв ≥2: ${redModels}/${redTotal}` : "Без данных резерва";
    const redTagCls = redTotal > 0 && zeroRouteCnt > 0
      ? "is-bad"
      : (redTotal > 0 && singleRouteCnt === 0 ? "is-confirm" : "is-warn");
    const slaRouteNote = redTotal > 0
      ? ` · одиночных маршрутов: ${singleRouteCnt}${zeroRouteCnt > 0 ? ` · без маршрута: ${zeroRouteCnt}` : ""}`
      : "";
    const slaCancelNote = cancelledCalls > 0 ? ` · отменено пользователем: ${cancelledCalls}` : "";
    const ttftDescText = ttftSamples > 0
      ? `Живые замеры продакшен-трафика (${ttftSamples} шт., ср. ${Number(s.avgTtftSec || 0).toFixed(2)}s). Выведено медленных маршрутов: ${slowDemotions} · сейчас в деприоритете: ${demotedCnt}.`
      : `Замеры появятся после первых потоковых ответов · порог деприоритета: ${slowThrSec.toFixed(1)}s.`;

    const slaHTML = `<div class="adm-ai-sla-grid">
      <div class="adm-ai-sla-card">
        <div class="adm-ai-sla-head">
          <span class="adm-ai-sla-eyebrow"><i class="adm-ai-dot" style="background:var(--confirm)"></i>ДОСТУПНОСТЬ · SLA</span>
          <span class="adm-ai-kpi-tag ${redTagCls} num">${esc(redBadge)}</span>
        </div>
        <div class="adm-ai-sla-val num ${slaCls}">${esc(slaValText)}</div>
        <div class="adm-ai-sla-desc small muted num">Автопереключение между провайдерами по факту трафика · кэш-попадания: ${s.cacheHitPct || 0}%${esc(slaRouteNote)}${esc(slaCancelNote)}.</div>
      </div>
      <div class="adm-ai-sla-card">
        <div class="adm-ai-sla-head">
          <span class="adm-ai-sla-eyebrow"><i class="adm-ai-dot" style="background:var(--accent)"></i>ПЕРВЫЙ ТОКЕН (TTFT)</span>
          <span class="adm-ai-kpi-tag ${ttftP95Sec > slowThrSec ? "is-warn" : "is-sky"} num">${ttftSamples > 0 ? `p95 ${ttftP95Sec.toFixed(2)}s` : `порог ${slowThrSec.toFixed(1)}s`}</span>
        </div>
        <div class="adm-ai-sla-val num">${esc(ttftValText)}</div>
        <div class="adm-ai-sla-desc small muted num">${esc(ttftDescText)}</div>
      </div>
    </div>`;

    // Полоса здоровья моделей (дополняет верхние карточки SLA/TTFT без дублирования)
    const errCls = (Number(s.errorCalls) || 0) === 0 ? "is-good" : "is-bad";
    const healthHTML = `<div class="adm-ai-health-card">
      <div class="adm-ai-health-top">
        <b>Здоровье производительности</b>
        <span class="adm-ai-health-stat">Задержка <b class="num">${Number(s.avgLatencySec || 0).toFixed(2)}с</b> (p95 ${Number(s.p95LatencySec || 0).toFixed(2)}с)</span>
        <span class="adm-ai-health-stat">Скорость <b class="num">${Number(s.throughputTps || 0).toFixed(1)} t/s</b></span>
        <span class="adm-ai-health-stat">Ошибки <b class="num ${errCls}">${Number(s.errorCalls) || 0}</b>${cancelledCalls > 0 ? ` <span class="muted">· отмены ${cancelledCalls}</span>` : ""}</span>
        <span class="adm-ai-health-stat muted">Ретраи ${Number(tel.sameModelRetries) || 0} · Склейки ${Number(tel.streamContinuations) || 0} · 429: ${s.rateLimitedCalls || 0}</span>
      </div>
      ${perfModels.length ? `<div class="adm-ai-model-pills">
        ${curMod !== "all" ? `<button type="button" class="adm-ai-model-pill is-reset" data-a="adm-ai-pick-model" data-model="${esc(curMod)}" title="Сбросить фильтр модели">× Все модели</button>` : ""}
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
                  <th>TTFT</th>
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
                  <td class="num" data-label="TTFT">${Number(pm.avgTtftSec || 0) > 0 ? `${Number(pm.avgTtftSec).toFixed(2)}с` : "—"}</td>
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

    return `<div class="${wrapCls}">${head}${tabs}${controlsHTML}${kpiHTML}${slaHTML}${healthHTML}${burnAndKeysHTML}${distCardHTML}${bottomCardHTML}</div>`;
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
    ACTIONS["adm-ai-pricing-refresh-cbr"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.refreshCbrRate !== "function") return;
      try {
        const res = await api.refreshCbrRate(false);
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        const nextPlans = Array.isArray(res && res.planLimits)
          ? res.planLimits
          : (Array.isArray(res && res.items) ? res.items : null);
        if (nextPlans) state.data.aiAnalytics.planLimits = nextPlans;
        if (res && Array.isArray(res.modelPrices)) state.data.aiAnalytics.modelPrices = res.modelPrices;
        const ps = (res && res.pricingSettings) || {};
        if (state.drafts && state.drafts.pricingSettings) {
          const prevDraft = state.drafts.pricingSettings;
          if (prevDraft.rateMode !== "manual") {
            state.drafts.pricingSettings = {
              discountPct: prevDraft.discountPct,
              rateMode: "cbr",
              usdRubRate: formatRubInput(ps.cbrUsdRubRate || ps.usdRubRate || (res && res.usdRubRate) || 95)
            };
          }
        }
        const rStr = formatRubVal(ps.cbrUsdRubRate || (res && res.usdRubRate) || 95);
        const dStr = ps.cbrRateDate ? ` (${ps.cbrRateDate})` : "";
        if (deps.toast) deps.toast(`Курс ЦБ РФ обновлён: ${rStr} ₽/$${dStr}`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-pricing-save"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.setPricingSettings !== "function") return;
      const { srv, cur } = ensurePricingSettingsDraft(state);
      const disc = parseRubInput(cur.discountPct, 95, true);
      if (!Number.isFinite(disc) || disc < 0 || disc > 95) {
        if (deps.toast) deps.toast("Укажите скидку 0–95%.", { tone: "bad" });
        return;
      }
      const rate = parseRubInput(cur.usdRubRate, 500, false);
      if (!Number.isFinite(rate) || rate < 10 || rate > 500) {
        if (deps.toast) deps.toast("Укажите курс USD/RUB от 10 до 500 ₽.", { tone: "bad" });
        return;
      }
      const cbrVal = srv && Number(srv.cbrUsdRubRate) > 0 ? Number(srv.cbrUsdRubRate) : 0;
      const matchesCbr = cur.rateMode !== "manual" || (cbrVal > 0 && Math.abs(rate - cbrVal) < 1e-4);
      const payload = matchesCbr
        ? { discountPct: Math.round(disc * 10000) / 10000, rateMode: "cbr" }
        : { discountPct: Math.round(disc * 10000) / 10000, rateMode: "manual", usdRubRate: Math.round(rate * 10000) / 10000 };
      try {
        const res = await api.setPricingSettings(payload);
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        const nextPlans = Array.isArray(res && res.planLimits)
          ? res.planLimits
          : (Array.isArray(res && res.items) ? res.items : null);
        if (nextPlans) state.data.aiAnalytics.planLimits = nextPlans;
        if (res && Array.isArray(res.modelPrices)) state.data.aiAnalytics.modelPrices = res.modelPrices;
        if (state.drafts) state.drafts.pricingSettings = null;
        if (deps.toast) deps.toast("Скидка подписки и конвертатор применены");
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-pricing-reset"] = async () => {
      const { srv } = ensurePricingSettingsDraft(state);
      if (srv && !srv.isCustom) {
        if (state.drafts) state.drafts.pricingSettings = null;
        if (deps.scheduleRender) deps.scheduleRender();
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetPricingSettings !== "function") return;
      try {
        const res = await api.resetPricingSettings();
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        const nextPlans = Array.isArray(res && res.planLimits)
          ? res.planLimits
          : (Array.isArray(res && res.items) ? res.items : null);
        if (nextPlans) state.data.aiAnalytics.planLimits = nextPlans;
        if (res && Array.isArray(res.modelPrices)) state.data.aiAnalytics.modelPrices = res.modelPrices;
        if (state.drafts) state.drafts.pricingSettings = null;
        if (deps.toast) deps.toast("Скидка подписки и курс API сброшены к умолчанию");
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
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
      const baseNorm = parseRubInput(cur.baseWeeklyNormRub, 1_000_000, true);
      const weeklyPct = parseRubInput(cur.weeklyUsagePct, 500, true);
      const win5Pct = cur.has5hLimit ? parseRubInput(cur.window5hPct, 100, true) : 0;
      if (
        !Number.isFinite(baseNorm) || baseNorm < 0 || baseNorm > 1_000_000
        || !Number.isFinite(weeklyPct) || weeklyPct < 0 || weeklyPct > 500
        || (cur.has5hLimit && (!Number.isFinite(win5Pct) || win5Pct < 0 || win5Pct > 100))
      ) {
        if (deps.toast) deps.toast("Укажите базу в ₽ (0–1 000 000), процент от нормы (0–500%) и 5ч окно (0–100%).", { tone: "bad" });
        return;
      }
      const { srv: psSrv, cur: psCur } = ensurePricingSettingsDraft(state);
      const psDirty = isPricingSettingsDirty(psSrv, psCur);
      let appliedPricingFirst = false;
      if (psDirty && typeof api.setPricingSettings === "function") {
        const disc = parseRubInput(psCur.discountPct, 95, true);
        if (!Number.isFinite(disc) || disc < 0 || disc > 95) {
          if (deps.toast) deps.toast("Укажите скидку 0–95%.", { tone: "bad" });
          return;
        }
        const rate = parseRubInput(psCur.usdRubRate, 500, false);
        if (!Number.isFinite(rate) || rate < 10 || rate > 500) {
          if (deps.toast) deps.toast("Укажите курс USD/RUB от 10 до 500 ₽.", { tone: "bad" });
          return;
        }
        const cbrVal = psSrv && Number(psSrv.cbrUsdRubRate) > 0 ? Number(psSrv.cbrUsdRubRate) : 0;
        const matchesCbr = psCur.rateMode !== "manual" || (cbrVal > 0 && Math.abs(rate - cbrVal) < 1e-4);
        const psPayload = matchesCbr
          ? { discountPct: Math.round(disc * 10000) / 10000, rateMode: "cbr" }
          : { discountPct: Math.round(disc * 10000) / 10000, rateMode: "manual", usdRubRate: Math.round(rate * 10000) / 10000 };
        try {
          const psRes = await api.setPricingSettings(psPayload);
          state.data.aiAnalytics = state.data.aiAnalytics || {};
          if (psRes && psRes.pricingSettings) state.data.aiAnalytics.pricingSettings = psRes.pricingSettings;
          if (psRes && psRes.usdRubRate != null) state.data.aiAnalytics.usdRubRate = psRes.usdRubRate;
          const nextPlans = Array.isArray(psRes && psRes.planLimits)
            ? psRes.planLimits
            : (Array.isArray(psRes && psRes.items) ? psRes.items : null);
          if (nextPlans) state.data.aiAnalytics.planLimits = nextPlans;
          if (psRes && Array.isArray(psRes.modelPrices)) state.data.aiAnalytics.modelPrices = psRes.modelPrices;
          if (state.drafts) state.drafts.pricingSettings = null;
          appliedPricingFirst = true;
        } catch (e) {
          if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
          return;
        }
      }
      try {
        const res = await api.setPlanLimit(planId, {
          has5hLimit: !!cur.has5hLimit,
          baseWeeklyNormRub: Math.round(baseNorm * 100) / 100,
          weeklyUsagePct: Math.round(weeklyPct * 100) / 100,
          window5hPct: cur.has5hLimit ? Math.round(win5Pct * 100) / 100 : 0
        });
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.planLimits = res.items;
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        delete draftsMap[planId];
        if (deps.toast) {
          deps.toast(
            appliedPricingFirst
              ? `Скидка/курс применены, лимит тарифа «${srv.name || planId}» сохранён`
              : `Лимит тарифа «${srv.name || planId}» сохранён`
          );
        }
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
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.planLimits = res.items;
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        delete draftsMap[planId];
        if (deps.toast) deps.toast(`Лимит тарифа «${(srv && srv.name) || planId}» сброшен к рекомендуемому`);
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
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.planLimits = res.items;
        if (res && res.pricingSettings) state.data.aiAnalytics.pricingSettings = res.pricingSettings;
        state.drafts = state.drafts || {};
        state.drafts.planLimits = {};
        if (deps.toast) deps.toast("Лимиты всех тарифов сброшены к рекомендуемым");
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
      const { pricingNums } = getProLimitsContext(state);
      const usdRubRate = pricingNums.usdRubRate;
      const curP = buildMergedModelPriceRow(srv, mpDrafts, usdRubRate);
      const inU = parseRubInput(curP.inputUsd, 5_000, false);
      const crU = parseRubInput(curP.cacheReadUsd, 5_000, false);
      const outU = parseRubInput(curP.outputUsd, 20_000, false);
      if (![inU, crU, outU].every((n) => Number.isFinite(n))) {
        if (deps.toast) deps.toast("Укажите корректные цены модели в $ за 1M токенов.", { tone: "bad" });
        return;
      }
      try {
        const res = await api.setModelPrice(srv.modelId || modelId, {
          inputUsd: inU,
          cacheReadUsd: crU,
          outputUsd: outU
        });
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.modelPrices = res.items;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        delete mpDrafts[modelId];
        if (srv.modelId) delete mpDrafts[srv.modelId];
        const inRubConv = Math.round(inU * usdRubRate * 100) / 100;
        const outRubConv = Math.round(outU * usdRubRate * 100) / 100;
        if (deps.toast) deps.toast(`Прайс «${srv.name || modelId}» сохранён (${formatUsdVal(inU)} / ${formatUsdVal(crU)} / ${formatUsdVal(outU)} · → ${formatRubVal(inRubConv)} / ${formatRubVal(outRubConv)} ₽)`);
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
        if (srv.modelId) delete mpDrafts[srv.modelId];
        if (deps.scheduleRender) deps.scheduleRender();
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.resetModelPrices !== "function") return;
      try {
        const res = await api.resetModelPrices((srv && srv.modelId) || modelId);
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.modelPrices = res.items;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        delete mpDrafts[modelId];
        if (srv && srv.modelId) delete mpDrafts[srv.modelId];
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
        state.data.aiAnalytics = state.data.aiAnalytics || {};
        if (res && Array.isArray(res.items)) state.data.aiAnalytics.modelPrices = res.items;
        if (res && res.usdRubRate != null) state.data.aiAnalytics.usdRubRate = res.usdRubRate;
        state.drafts = state.drafts || {};
        state.drafts.modelPrices = {};
        if (deps.toast) deps.toast("Прайс всех моделей сброшен к базовым значениям");
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-models-provider"] = (el) => {
      const val = String((el && el.dataset && el.dataset.v) || "all").trim().toLowerCase();
      ensureModelCatalogState(state).providerFilter = val || "all";
      if (deps.scheduleRender) deps.scheduleRender();
    };
    ACTIONS["adm-ai-models-status"] = (el) => {
      const val = String((el && el.dataset && el.dataset.v) || "all").trim().toLowerCase();
      ensureModelCatalogState(state).statusFilter = val || "all";
      if (deps.scheduleRender) deps.scheduleRender();
    };
    ACTIONS["adm-ai-model-edit"] = (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim();
      const d = state.data && state.data.aiAnalytics;
      const items = (d && Array.isArray(d.modelCatalog)) ? d.modelCatalog : [];
      const row = items.find((m) => m && m.id === modelId);
      if (!row) return;
      const mc = ensureModelCatalogState(state);
      mc.form = {
        editingId: row.id,
        modelId: row.id,
        name: row.name || "",
        apiModel: row.apiModel || row.id,
        provider: row.provider || "",
        requiredPlan: row.requiredPlan || "",
        sub: row.sub || "",
        badge: row.badge || "",
        tone: row.tone || "",
        thinkingCsv: Array.isArray(row.thinkingLevels) ? row.thinkingLevels.join(", ") : "",
        defaultEffort: row.defaultEffort || "",
        contextWindow: row.contextWindow ? String(row.contextWindow) : "",
        baseUrl: row.baseUrl || "",
        recommended: Boolean(row.recommended),
        isDefault: Boolean(row.isDefault),
        enabled: row.enabled !== false
      };
      if (deps.scheduleRender) deps.scheduleRender();
      const doc = root.document;
      if (doc && typeof doc.getElementById === "function" && typeof setTimeout === "function") {
        setTimeout(() => {
          const card = doc.getElementById("adm-ai-model-form-card");
          if (card && typeof card.scrollIntoView === "function") {
            card.scrollIntoView({ behavior: "smooth", block: "start" });
          }
        }, 0);
      }
    };
    ACTIONS["adm-ai-model-edit-cancel"] = () => {
      const mc = ensureModelCatalogState(state);
      mc.form = emptyModelFormState();
      if (deps.scheduleRender) deps.scheduleRender();
    };
    ACTIONS["adm-ai-model-toggle"] = async (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim();
      if (!modelId) return;
      const nextEnabled = String((el && el.dataset && el.dataset.enabled) || "1") !== "0";
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelToggle !== "function") return;
      try {
        const res = await api.aiModelToggle(modelId, nextEnabled);
        applyCatalogResponse(state, res);
        if (deps.toast) deps.toast(nextEnabled ? `Модель «${modelId}» включена` : `Модель «${modelId}» скрыта от пользователей`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-model-default"] = async (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim();
      if (!modelId) return;
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelUpsert !== "function") return;
      try {
        const res = await api.aiModelUpsert({ modelId, isDefault: true, enabled: true });
        applyCatalogResponse(state, res);
        if (deps.toast) deps.toast(`Модель «${modelId}» назначена по умолчанию`);
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-model-delete"] = async (el) => {
      const modelId = String((el && el.dataset && el.dataset.id) || "").trim();
      if (!modelId) return;
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelDelete !== "function") return;
      try {
        const res = await api.aiModelDelete(modelId);
        applyCatalogResponse(state, res);
        const mc = ensureModelCatalogState(state);
        if (mc.form && mc.form.editingId === modelId) mc.form = emptyModelFormState();
        if (deps.toast) {
          deps.toast(res && res.mode === "disabled" ? `Встроенная модель «${modelId}» скрыта из каталога` : `Модель «${modelId}» удалена из каталога`);
        }
        if (deps.scheduleRender) deps.scheduleRender();
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      }
    };
    ACTIONS["adm-ai-models-sync"] = async () => {
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelSync !== "function") return;
      const mc = ensureModelCatalogState(state);
      mc.busy = true;
      if (deps.scheduleRender) deps.scheduleRender();
      try {
        const res = await api.aiModelSync(false);
        applyCatalogResponse(state, res);
        const addedCnt = Array.isArray(res && res.added)
          ? res.added.length
          : (Number((res && res.added) || 0) || 0);
        if (deps.toast) deps.toast(addedCnt ? `Синхронизация завершена: добавлено моделей — ${addedCnt}` : "Каталог уже синхронизирован с New-API и ключами");
      } catch (e) {
        if (deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      } finally {
        mc.busy = false;
        if (deps.scheduleRender) deps.scheduleRender();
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
    FORMS["adm-ai-model-save"] = async (form) => {
      const mc = ensureModelCatalogState(state);
      const q = (n) => (form && form.querySelector ? form.querySelector(`[name='${n}']`) : null);
      const readStr = (n, fallback) => {
        const el = q(n);
        return el ? String(el.value || "").trim() : String(fallback || "").trim();
      };
      const readBool = (n, fallback) => {
        const el = q(n);
        return el ? Boolean(el.checked) : Boolean(fallback);
      };
      const f = mc.form || emptyModelFormState();
      const modelId = readStr("modelId", f.modelId);
      if (!modelId) {
        if (deps && deps.toast) deps.toast("Укажите ID модели.", { tone: "bad" });
        return;
      }
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelUpsert !== "function") return;

      const thinkRaw = readStr("thinkingCsv", f.thinkingCsv);
      const thinkList = thinkRaw ? thinkRaw.split(",").map((s) => s.trim()).filter(Boolean) : (f.editingId ? [] : undefined);
      const ctxRaw = readStr("contextWindow", f.contextWindow);
      const ctxNum = ctxRaw ? Number(ctxRaw) : undefined;
      const payload = {
        modelId,
        name: readStr("name", f.name) || undefined,
        apiModel: readStr("apiModel", f.apiModel) || undefined,
        provider: readStr("provider", f.provider) || undefined,
        requiredPlan: readStr("requiredPlan", f.requiredPlan) || undefined,
        sub: f.editingId ? readStr("sub", f.sub) : (readStr("sub", f.sub) || undefined),
        badge: f.editingId ? readStr("badge", f.badge) : (readStr("badge", f.badge) || undefined),
        tone: readStr("tone", f.tone) || undefined,
        defaultEffort: readStr("defaultEffort", f.defaultEffort) || undefined,
        baseUrl: f.editingId ? readStr("baseUrl", f.baseUrl) : (readStr("baseUrl", f.baseUrl) || undefined),
        enabled: readBool("enabled", f.enabled !== false),
        recommended: readBool("recommended", f.recommended),
        isDefault: readBool("isDefault", f.isDefault)
      };
      if (thinkList !== undefined) payload.thinkingLevels = thinkList;
      if (ctxNum && Number.isFinite(ctxNum) && ctxNum > 0) payload.contextWindow = Math.round(ctxNum);

      mc.busy = true;
      if (deps.scheduleRender) deps.scheduleRender();
      try {
        const res = await api.aiModelUpsert(payload);
        applyCatalogResponse(state, res);
        const wasEdit = Boolean(f.editingId);
        mc.form = emptyModelFormState();
        if (deps.toast) deps.toast(wasEdit ? `Модель «${modelId}» обновлена` : `Модель «${modelId}» добавлена в каталог`);
      } catch (e) {
        if (deps && deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
      } finally {
        mc.busy = false;
        if (deps.scheduleRender) deps.scheduleRender();
      }
    };
  }

  function syncLimitsLiveDom(state) {
    const doc = root.document;
    if (!doc || typeof doc.getElementById !== "function") return;
    const d = (state && state.data && state.data.aiAnalytics) || null;
    const planItems = Array.isArray(d && d.planLimits) ? d.planLimits : [];
    const priceItems = Array.isArray(d && d.modelPrices) ? d.modelPrices : [];
    const draftsMap = ensurePlanLimitDrafts(state);
    const mpDrafts = ensureModelPriceDrafts(state);
    const { srv: psSrv, cur: psCur } = ensurePricingSettingsDraft(state);
    const { proLimit5hRub, proLimit7dRub, opusBlended, benchName, benchModelId, pricingNums } = getProLimitsContext(state);
    const usdRubRate = pricingNums.usdRubRate;
    const rateSrcTxt = formatRateSourceText(psSrv, pricingNums.rateMode, usdRubRate);

    const multEl = doc.getElementById("adm-lim-discount-mult");
    if (multEl) multEl.textContent = `Множитель API: ×${formatRubInput(pricingNums.discountMultiplier)}`;
    const cbrInlineEl = doc.getElementById("adm-lim-cbr-inline");
    if (cbrInlineEl) cbrInlineEl.textContent = formatCbrPillText(psSrv);
    const rateHintEl = doc.getElementById("adm-lim-rate-hint");
    if (rateHintEl) rateHintEl.textContent = formatRateHintText(psSrv, pricingNums);
    const formulaRateEl = doc.getElementById("adm-lim-formula-rate");
    if (formulaRateEl) formulaRateEl.textContent = formatRubVal(usdRubRate);
    const formulaSrcEl = doc.getElementById("adm-lim-formula-src");
    if (formulaSrcEl) formulaSrcEl.textContent = rateSrcTxt;
    const prevEl = doc.getElementById("adm-lim-discount-preview");
    if (prevEl) prevEl.innerHTML = renderDiscountPreviewStripHTML(planItems, pricingNums, draftsMap);
    const psSaveBtn = doc.getElementById("adm-lim-pricing-save");
    if (psSaveBtn && psSaveBtn.classList) {
      const psDirty = isPricingSettingsDirty(psSrv, psCur);
      psSaveBtn.classList.toggle("is-primary", psDirty);
      psSaveBtn.classList.toggle("is-subtle", !psDirty);
    }
    const mpRateLbl = doc.getElementById("adm-mp-rate-lbl");
    if (mpRateLbl) mpRateLbl.textContent = formatRubVal(usdRubRate);
    const mpRateSrc = doc.getElementById("adm-mp-rate-src");
    if (mpRateSrc) mpRateSrc.textContent = rateSrcTxt;

    const formulaEl = doc.getElementById("adm-lim-opus-formula");
    if (formulaEl) {
      const opusSrv = (benchModelId && priceItems.find((it) => it && it.modelId === benchModelId)) || pickBenchmarkModelRow(priceItems);
      const opusMerged = opusSrv ? buildMergedModelPriceRow(opusSrv, mpDrafts, usdRubRate) : null;
      const opusInUsd = opusMerged ? parseRubInput(opusMerged.inputUsd, 5_000, false) : NaN;
      const opusCrUsd = opusMerged ? parseRubInput(opusMerged.cacheReadUsd, 5_000, false) : NaN;
      const opusOutUsd = opusMerged ? parseRubInput(opusMerged.outputUsd, 20_000, false) : NaN;
      const hasBenchPrices = Number.isFinite(opusInUsd) && Number.isFinite(opusCrUsd) && Number.isFinite(opusOutUsd) && opusSrv;
      const opusInRub = hasBenchPrices ? Math.round(opusInUsd * usdRubRate * 100) / 100 : 0;
      const opusCrRub = hasBenchPrices ? Math.round(opusCrUsd * usdRubRate * 100) / 100 : 0;
      const opusOutRub = hasBenchPrices ? Math.round(opusOutUsd * usdRubRate * 100) / 100 : 0;
      formulaEl.textContent = hasBenchPrices
        ? `Ориентир: ${benchName || opusSrv.name || opusSrv.modelId} (${formatUsdVal(opusInUsd)} / ${formatUsdVal(opusCrUsd)} / ${formatUsdVal(opusOutUsd)} за 1M → ${formatRubVal(opusInRub)} / ${formatRubVal(opusCrRub)} / ${formatRubVal(opusOutRub)} ₽) · расход на 100% сходится с аналитикой «По пользователям».`
        : "Эталонная платная модель не выбрана — тарифные лимиты считаются напрямую в долларах и рублях.";
    }

    planItems.forEach((pit) => {
      if (!pit || !pit.planId) return;
      const pid = pit.planId;
      const curLim = buildMergedPlanLimitRow(pit, draftsMap);
      const derived = computePlanRowDerived(pit, curLim, pricingNums);
      const isFree = pid === "free" && !(derived.baseNormRub > 0);
      const bHint = doc.getElementById(`adm-lim-base-hint-${pid}`);
      if (bHint) bHint.textContent = formatBaseNormHint(derived, pricingNums, isFree);
      const h5 = doc.getElementById(`adm-lim-hint-rub5-${pid}`);
      if (h5) h5.textContent = formatLimitRubHint(derived.limit5hRub, derived.limit5hUsd, curLim.has5hLimit, opusBlended, benchName, isFree);
      const h7 = doc.getElementById(`adm-lim-hint-rub7-${pid}`);
      if (h7) h7.textContent = formatLimitRubHint(derived.limit7dRub, derived.limit7dUsd, true, opusBlended, benchName, isFree);
      const budEl = doc.getElementById(`adm-lim-budget-${pid}`);
      if (budEl) budEl.innerHTML = renderPlanBudgetCellHTML(pit, derived, curLim.has5hLimit);
      const saveBtn = doc.getElementById(`adm-lim-save-${pid}`);
      if (saveBtn && saveBtn.classList) {
        const dirty = isPlanLimitDirty(pit, curLim);
        saveBtn.classList.toggle("is-primary", dirty);
        saveBtn.classList.toggle("is-subtle", !dirty);
      }
    });

    priceItems.forEach((mp) => {
      if (!mp || !mp.modelId) return;
      const safeId = safeModelDomId(mp.modelId);
      const curP = buildMergedModelPriceRow(mp, mpDrafts, usdRubRate);
      const defInU = mp.defaultInputUsd != null ? mp.defaultInputUsd : _serverModelUsdNum(mp, "defaultInputUsd", "defaultInputRub", usdRubRate);
      const defCrU = mp.defaultCacheReadUsd != null ? mp.defaultCacheReadUsd : _serverModelUsdNum(mp, "defaultCacheReadUsd", "defaultCacheReadRub", usdRubRate);
      const defOutU = mp.defaultOutputUsd != null ? mp.defaultOutputUsd : _serverModelUsdNum(mp, "defaultOutputUsd", "defaultOutputRub", usdRubRate);
      const subIn = doc.getElementById(`adm-mp-sub-in-${safeId}`);
      if (subIn) subIn.textContent = formatModelPriceSubHint(curP.inputUsd, defInU, usdRubRate);
      const subCr = doc.getElementById(`adm-mp-sub-cr-${safeId}`);
      if (subCr) subCr.textContent = formatModelPriceSubHint(curP.cacheReadUsd, defCrU, usdRubRate);
      const subOut = doc.getElementById(`adm-mp-sub-out-${safeId}`);
      if (subOut) subOut.textContent = formatModelPriceSubHint(curP.outputUsd, defOutU, usdRubRate);
      const capEl = doc.getElementById(`adm-mp-cap-${safeId}`);
      if (capEl) capEl.textContent = formatProCapacityHint(curP.inputUsd, curP.cacheReadUsd, curP.outputUsd, proLimit5hRub, proLimit7dRub, usdRubRate);
      const saveBtn = doc.getElementById(`adm-mp-save-${safeId}`);
      if (saveBtn && saveBtn.classList) {
        const dirty = isModelPriceDirty(mp, curP, usdRubRate);
        saveBtn.classList.toggle("is-primary", dirty);
        saveBtn.classList.toggle("is-subtle", !dirty);
      }
    });
  }

  function handleInput(el, state) {
    if (!el || !el.dataset) return false;
    const kind = el.dataset.admInput;
    if (!kind) return false;
    if (kind === "ai-pricing-discount" || kind === "ai-pricing-rate") {
      const { srv, cur } = ensurePricingSettingsDraft(state);
      const rawVal = String(el.value || "");
      let nextMode = cur.rateMode;
      if (kind === "ai-pricing-rate") {
        const parsedRate = parseRubInput(rawVal, 500, false);
        const cbr = srv && Number(srv.cbrUsdRubRate) > 0 ? Number(srv.cbrUsdRubRate) : 0;
        nextMode = (cbr > 0 && Number.isFinite(parsedRate) && Math.abs(parsedRate - cbr) < 1e-4) ? "cbr" : "manual";
      }
      state.drafts = state.drafts || {};
      state.drafts.pricingSettings = {
        discountPct: kind === "ai-pricing-discount" ? rawVal : cur.discountPct,
        rateMode: nextMode,
        usdRubRate: kind === "ai-pricing-rate" ? rawVal : cur.usdRubRate
      };
      syncLimitsLiveDom(state);
      return true;
    }
    if (kind === "ai-model-price-in" || kind === "ai-model-price-cache" || kind === "ai-model-price-out") {
      const modelId = String(el.dataset.id || "").trim().toLowerCase();
      if (!modelId) return false;
      const srv = getModelPriceServerRow(state, modelId);
      if (!srv) return false;
      const mpDrafts = ensureModelPriceDrafts(state);
      const { pricingNums } = getProLimitsContext(state);
      const curP = buildMergedModelPriceRow(srv, mpDrafts, pricingNums.usdRubRate);
      const rawVal = String(el.value || "");
      if (kind === "ai-model-price-in") curP.inputUsd = rawVal;
      else if (kind === "ai-model-price-cache") curP.cacheReadUsd = rawVal;
      else curP.outputUsd = rawVal;
      mpDrafts[modelId] = curP;
      syncLimitsLiveDom(state);
      return true;
    }
    if (kind === "ai-plan-limit-base" || kind === "ai-plan-limit-pct5" || kind === "ai-plan-limit-pct7") {
      const planId = String(el.dataset.id || "").trim().toLowerCase();
      if (!planId) return false;
      const srv = getPlanLimitServerRow(state, planId);
      if (!srv) return false;
      const draftsMap = ensurePlanLimitDrafts(state);
      const cur = buildMergedPlanLimitRow(srv, draftsMap);
      const rawVal = String(el.value || "");
      if (kind === "ai-plan-limit-base") cur.baseWeeklyNormRub = rawVal;
      else if (kind === "ai-plan-limit-pct5") cur.window5hPct = rawVal;
      else cur.weeklyUsagePct = rawVal;
      cur.usePercentMode = true;
      draftsMap[planId] = cur;
      syncLimitsLiveDom(state);
      return true;
    }
    if (kind === "ai-models-search") {
      const mc = ensureModelCatalogState(state);
      mc.searchQ = String(el.value || "");
      const doc = root.document;
      const d = state.data && state.data.aiAnalytics;
      const items = (d && Array.isArray(d.modelCatalog)) ? d.modelCatalog : [];
      if (doc && typeof doc.getElementById === "function") {
        const tbody = doc.getElementById("adm-ai-models-tbody");
        if (tbody) {
          const defId = String((d && d.defaultModelId) || "");
          const keysByModel = buildKeysByModelMap(d);
          tbody.innerHTML = renderModelsTableRowsHTML(items, mc, defId, keysByModel);
        }
        const cntEl = doc.getElementById("adm-ai-models-count");
        if (cntEl) {
          const visibleCount = items.filter((m) => modelRowMatchesFilters(m, mc)).length;
          cntEl.textContent = `Показано: ${visibleCount} из ${items.length}`;
        }
      }
      return true;
    }
    if (kind === "ai-model-id-inp" || kind.startsWith("ai-model-form-")) {
      const mc = ensureModelCatalogState(state);
      const val = String(el.value || "");
      if (kind === "ai-model-id-inp") mc.form.modelId = val;
      else if (kind === "ai-model-form-name") mc.form.name = val;
      else if (kind === "ai-model-form-api") mc.form.apiModel = val;
      else if (kind === "ai-model-form-sub") mc.form.sub = val;
      else if (kind === "ai-model-form-badge") mc.form.badge = val;
      else if (kind === "ai-model-form-thinking") mc.form.thinkingCsv = val;
      else if (kind === "ai-model-form-effort") mc.form.defaultEffort = val;
      else if (kind === "ai-model-form-ctx") mc.form.contextWindow = val;
      else if (kind === "ai-model-form-base") mc.form.baseUrl = val;
      const doc = root.document;
      const prevEl = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-ai-model-live-preview") : null;
      if (prevEl) prevEl.innerHTML = renderModelFormPreviewHTML(mc.form);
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
    if (kind && kind.startsWith("ai-model-form-")) {
      const mc = ensureModelCatalogState(state);
      if (kind === "ai-model-form-plan") mc.form.requiredPlan = String(el.value || "");
      else if (kind === "ai-model-form-provider") mc.form.provider = String(el.value || "");
      else if (kind === "ai-model-form-tone") mc.form.tone = String(el.value || "");
      else if (kind === "ai-model-form-enabled") mc.form.enabled = !!el.checked;
      else if (kind === "ai-model-form-rec") mc.form.recommended = !!el.checked;
      else if (kind === "ai-model-form-default") mc.form.isDefault = !!el.checked;
      const doc = root.document;
      const prevEl = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-ai-model-live-preview") : null;
      if (prevEl) prevEl.innerHTML = renderModelFormPreviewHTML(mc.form);
      return true;
    }
    if (kind === "ai-model-plan") {
      const modelId = String((el.dataset && el.dataset.id) || "").trim();
      const nextPlan = String(el.value || "").trim().toLowerCase();
      if (!modelId || !nextPlan) return false;
      const api = deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin);
      if (!api || typeof api.aiModelUpsert !== "function") return false;
      api.aiModelUpsert({ modelId, requiredPlan: nextPlan }).then((res) => {
        applyCatalogResponse(state, res);
        if (deps && deps.toast) deps.toast(`Тариф модели «${modelId}» обновлён (${PLAN_LABELS_RU[nextPlan] || nextPlan})`);
        if (deps && typeof deps.scheduleRender === "function") deps.scheduleRender();
      }).catch((e) => {
        if (deps && deps.toast && deps.errText) deps.toast(deps.errText(e), { tone: "bad" });
        if (deps && typeof deps.scheduleRender === "function") deps.scheduleRender();
      });
      return true;
    }
    if (kind === "ai-plan-limit-has5h") {
      const planId = String(el.dataset.id || "").trim().toLowerCase();
      if (!planId) return false;
      const srv = getPlanLimitServerRow(state, planId);
      if (!srv) return false;
      const draftsMap = ensurePlanLimitDrafts(state);
      const cur = buildMergedPlanLimitRow(srv, draftsMap);
      cur.has5hLimit = !!el.checked;
      cur.usePercentMode = true;
      if (cur.has5hLimit) {
        const curW5 = parseRubInput(cur.window5hPct, 100, true);
        if (!Number.isFinite(curW5) || curW5 <= 0) cur.window5hPct = "20";
      }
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
    pickNonOverlappingXTicks,
    fmtCompactNum,
    fmtMoney
  };
})();
