/* Раздел «Уведомления» админ-панели: правила авто-напоминаний, ручная рассылка и история (/admin -> admin-notifications). */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const { esc = (s) => String(s == null ? "" : s) } = EGE.utils || {};

  const SAMPLE_VARS = {
    plan: "Про",
    price: "1 990 ₽",
    expiresAt: "05.12.2026 в 18:00 МСК",
    renewUrl: "https://vektor-ege.ru/teacher-agent?sub_renew=pro"
  };

  function applyPlaceholders(text, extraVars) {
    let out = String(text || "");
    const vars = Object.assign({}, SAMPLE_VARS, extraVars || {});
    Object.keys(vars).forEach((k) => {
      out = out.split("{" + k + "}").join(String(vars[k] != null ? vars[k] : ""));
    });
    return out;
  }

  function fmtDateTime(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return String(iso).slice(0, 16);
      return d.toLocaleString("ru-RU", {
        day: "2-digit",
        month: "2-digit",
        year: "2-digit",
        hour: "2-digit",
        minute: "2-digit"
      });
    } catch (e) {
      return String(iso).slice(0, 16);
    }
  }

  function channelBadgeHTML(chan) {
    const c = String(chan || "telegram").toLowerCase();
    if (c === "site") return `<span class="adm-status is-warn">На сайте</span>`;
    if (c === "both") return `<span class="adm-status is-ok">Telegram + Сайт</span>`;
    return `<span class="adm-status adm-ntf-chan-tg">Telegram</span>`;
  }

  function reminderKindLabel(kind) {
    const k = String(kind || "").toLowerCase();
    if (k === "24h" || k === "24h_site") return "За 1 день";
    if (k === "3d") return "За 3 дня";
    if (k === "expired") return "Истекла";
    return k || "—";
  }

  function audienceLabel(aud, summary) {
    const s = summary || {};
    const a = String(aud || "self");
    if (a === "self") return "Только себе (тест)";
    if (a === "expiring_24h") return `Истекает ≤ 24 ч (${Number(s.expiring24hCount || 0)})`;
    if (a === "expiring_72h") return `Истекает ≤ 72 ч (${Number(s.expiring72hCount || 0)})`;
    if (a === "paid") return `Активная подписка (${Number(s.activePaidCount || 0)})`;
    if (a === "free") return `Бесплатный тариф (${Number(s.freeUsersCount || 0)})`;
    if (a === "all") return `Все пользователи (${Number(s.totalUsersCount || 0)})`;
    if (a === "user") return "Конкретный пользователь";
    if (a.startsWith("user:")) return `Пользователь #${a.slice(5)}`;
    return a;
  }

  function estimateAudienceCount(aud, summary) {
    const s = summary || {};
    if (aud === "self" || aud === "user") return 1;
    if (aud === "expiring_24h") return Number(s.expiring24hCount || 0);
    if (aud === "expiring_72h") return Number(s.expiring72hCount || 0);
    if (aud === "paid") return Number(s.activePaidCount || 0);
    if (aud === "free") return Number(s.freeUsersCount || 0);
    if (aud === "all") return Number(s.totalUsersCount || 0);
    return 0;
  }

  function ensureRuleDraft(state, rule) {
    state.ntfRules = state.ntfRules || {};
    const existing = state.ntfRules[rule.id];
    if (existing && existing.dirty) return existing;
    const fresh = {
      enabled: rule.enabled !== false,
      leadHours: Number(rule.leadHours != null ? rule.leadHours : 24),
      titleTemplate: String(rule.titleTemplate || ""),
      bodyTemplate: String(rule.bodyTemplate || ""),
      buttonText: String(rule.buttonText || ""),
      buttonUrl: String(rule.buttonUrl || ""),
      dirty: false
    };
    state.ntfRules[rule.id] = fresh;
    return fresh;
  }

  function syncRuleDraftFromServer(state, rules) {
    state.ntfRules = state.ntfRules || {};
    (Array.isArray(rules) ? rules : []).forEach((r) => {
      state.ntfRules[r.id] = {
        enabled: r.enabled !== false,
        leadHours: Number(r.leadHours != null ? r.leadHours : 24),
        titleTemplate: String(r.titleTemplate || ""),
        bodyTemplate: String(r.bodyTemplate || ""),
        buttonText: String(r.buttonText || ""),
        buttonUrl: String(r.buttonUrl || ""),
        dirty: false
      };
    });
  }

  function ensureBroadcastState(state) {
    if (!state.ntfBroadcast || typeof state.ntfBroadcast !== "object") {
      state.ntfBroadcast = {
        channel: "telegram",
        audience: "self",
        targetUser: "",
        title: "",
        body: "",
        buttonText: "",
        buttonUrl: "",
        respectMute: true,
        armed: false,
        busy: false,
        lastResult: null
      };
    }
    return state.ntfBroadcast;
  }

  function buildSampleVars(siteUrl) {
    const base = String(siteUrl || "").trim().replace(/\/+$/, "");
    return Object.assign({}, SAMPLE_VARS, {
      renewUrl: (base || "https://vektor-ege.ru") + "/teacher-agent?sub_renew=pro"
    });
  }

  function renderTelegramBubbleHTML(title, body, btnText, btnUrl) {
    const bodyHtml = esc(body || "Текст сообщения…").replace(/\n/g, "<br>");
    const cleanBtn = String(btnText || "").trim();
    const cleanUrl = String(btnUrl || "").trim();
    const btnHtml = cleanBtn
      ? `<div class="adm-ntf-tg-btn">${esc(cleanBtn)}${cleanUrl ? ` <span class="muted small">↗</span>` : ""}</div>`
      : "";
    return `<div class="adm-ntf-preview-box">
      <div class="adm-ntf-preview-lbl">Предпросмотр Telegram</div>
      <div class="adm-ntf-tg-bubble">
        ${title ? `<div class="adm-ntf-tg-title">${esc(title)}</div>` : ""}
        <div class="adm-ntf-tg-body">${bodyHtml}</div>
      </div>
      ${btnHtml}
    </div>`;
  }

  function renderSiteToastHTML(title, body, btnText) {
    const cleanBtn = String(btnText || "").trim();
    return `<div class="adm-ntf-preview-box">
      <div class="adm-ntf-preview-lbl">Предпросмотр на сайте (тост + колокольчик)</div>
      <div class="adm-ntf-site-toast">
        <span class="adm-ntf-site-dot" aria-hidden="true"></span>
        <div class="adm-ntf-site-copy">
          <b>${esc(title || "Уведомление Вектор")}</b>
          <span>${esc(body || "Текст сообщения…")}</span>
          ${cleanBtn ? `<span class="adm-ntf-site-link">${esc(cleanBtn)} ↗</span>` : ""}
        </div>
      </div>
    </div>`;
  }

  function renderRulePreviewHTML(rule, draft, siteUrl) {
    const vars = buildSampleVars(siteUrl);
    const title = applyPlaceholders(draft.titleTemplate, vars);
    const body = applyPlaceholders(draft.bodyTemplate, vars);
    if (rule.channel === "site") {
      return renderSiteToastHTML(title, body, "");
    }
    const btnText = applyPlaceholders(draft.buttonText, vars);
    const btnUrl = applyPlaceholders(draft.buttonUrl, vars);
    return renderTelegramBubbleHTML(title, body, btnText, btnUrl);
  }

  function renderBroadcastPreviewHTML(b) {
    const title = String(b.title || "").trim() || "Уведомление Вектор";
    const body = String(b.body || "").trim();
    const btnText = String(b.buttonText || "").trim();
    const btnUrl = String(b.buttonUrl || "").trim();
    const parts = [];
    if (b.channel === "telegram" || b.channel === "both") {
      parts.push(renderTelegramBubbleHTML(title, body, btnText, btnUrl));
    }
    if (b.channel === "site" || b.channel === "both") {
      parts.push(renderSiteToastHTML(title, body, btnText));
    }
    return parts.join("");
  }

  function renderKpiSectionHTML(summary) {
    const s = summary || {};
    const items = [
      {
        label: "Истекают ≤ 24 ч",
        value: String(Number(s.expiring24hCount || 0)),
        delta: `≤ 72 ч: ${Number(s.expiring72hCount || 0)}`,
        tone: Number(s.expiring24hCount || 0) > 0 ? "notif" : "confirm",
        note: `Активных подписок: ${Number(s.activePaidCount || 0)}`
      },
      {
        label: "Telegram активны",
        value: String(Number(s.tgActiveCount || 0)),
        delta: `Привязано: ${Number(s.tgTotalBindings || 0)}`,
        tone: "accent",
        note: `Отключили уведомления: ${Number(s.tgMutedCount || 0)}`
      },
      {
        label: "Авто-напоминания (7 дн.)",
        value: String(Number(s.autoSent7d || 0)),
        delta: `Всего: ${Number(s.autoSentTotal || 0)}`,
        tone: "pro",
        note: "Триггеры 24 ч / 3 дн. / истекла"
      },
      {
        label: "Ручных рассылок",
        value: String(Number(s.campaignsTotal || 0)),
        delta: `Пользователей: ${Number(s.totalUsersCount || 0)}`,
        tone: "gold",
        note: "Отправки из админ-панели"
      }
    ];
    if (EGE.kit && typeof EGE.kit.adminKpiGridHTML === "function") {
      return EGE.kit.adminKpiGridHTML(items);
    }
    return `<div class="adm-kpi-grid">${items.map((it) => `<div class="adm-kpi-card" data-tone="${esc(it.tone)}">
      <div class="adm-kpi-top"><span class="adm-kpi-lbl">${esc(it.label)}</span><span class="adm-kpi-delta">${esc(it.delta)}</span></div>
      <div class="adm-kpi-val num">${esc(it.value)}</div>
      <div class="adm-kpi-note">${esc(it.note)}</div>
    </div>`).join("")}</div>`;
  }

  function renderRulesSubtabHTML(data, state) {
    const rules = Array.isArray(data.rules) ? data.rules : [];
    const summary = data.summary || {};
    const siteUrl = data.siteUrl || "";
    const botTag = data.botUsername ? `@${data.botUsername}` : "Telegram-бот";

    const statusBar = `<div class="adm-section-card adm-ntf-bar">
      <div class="adm-ntf-bar-meta">
        <span class="adm-status ${data.botConfigured ? "is-ok" : "is-warn"}">${esc(botTag)}${data.botConfigured ? " подключён" : " не настроен"}</span>
        <span class="adm-status ${data.adminSelfChatLinked ? "is-ok" : "is-warn"}">${data.adminSelfChatLinked ? "Ваш Telegram привязан" : "Ваш Telegram не привязан"}</span>
        <span class="small muted">Планировщик проверяет подписки каждые несколько минут и не дублирует уже отправленное напоминание.</span>
      </div>
      <div class="adm-ntf-bar-actions">
        <button type="button" class="btn soft sm" data-a="adm-ntf-run-reminders">Проверить сейчас</button>
        <button type="button" class="btn ghost sm" data-a="adm-ntf-reset-all">Сбросить все правила</button>
      </div>
    </div>`;

    const cardsHTML = rules.map((r) => {
      const d = ensureRuleDraft(state, r);
      const phs = Array.isArray(r.placeholders) ? r.placeholders : [];
      const phChips = phs.length
        ? `<div class="adm-ntf-ph-row">
            <span class="small muted">Переменные:</span>
            ${phs.map((ph) => `<button type="button" class="adm-ntf-ph-chip" data-a="adm-ntf-insert-ph" data-id="${esc(r.id)}" data-v="${esc(ph)}" title="Вставить в текст">${esc(ph)}</button>`).join("")}
          </div>`
        : "";
      const btnInputs = r.channel !== "site"
        ? `<div class="adm-ntf-two-col">
            <label class="adm-ntf-field">
              <span class="small muted">Текст кнопки</span>
              <input type="text" class="adm-inp" maxlength="64" value="${esc(d.buttonText)}" data-adm-input="ntf-rule-btntext" data-id="${esc(r.id)}" placeholder="🔄 Продлить «{plan}»">
            </label>
            <label class="adm-ntf-field">
              <span class="small muted">Ссылка кнопки</span>
              <input type="text" class="adm-inp" maxlength="500" value="${esc(d.buttonUrl)}" data-adm-input="ntf-rule-btnurl" data-id="${esc(r.id)}" placeholder="{renewUrl}">
            </label>
          </div>`
        : "";
      const leadInput = r.leadEditable
        ? `<label class="adm-ntf-field adm-ntf-lead-field">
            <span class="small muted">За сколько часов до окончания</span>
            <input type="number" class="adm-inp num" min="1" max="336" step="1" value="${esc(String(d.leadHours))}" data-adm-input="ntf-rule-lead" data-id="${esc(r.id)}">
          </label>`
        : `<div class="adm-ntf-lead-note small muted">Триггер: в течение 24 ч после истечения</div>`;

      return `<div class="adm-section-card adm-ntf-rule-card${d.enabled ? "" : " is-disabled"}">
        <div class="adm-ntf-rule-head">
          <div class="stack" style="gap:4px">
            <div class="adm-ntf-rule-badges">
              ${channelBadgeHTML(r.channel)}
              ${r.customized ? `<span class="adm-status">Изменено</span>` : `<span class="adm-status">По умолчанию</span>`}
              ${d.dirty ? `<span class="adm-status is-warn">Не сохранено</span>` : ""}
            </div>
            <h2 class="h3" style="margin:0">${esc(r.name)}</h2>
            <p class="small muted" style="margin:0">${esc(r.description)}</p>
          </div>
          <label class="adm-ntf-switch">
            <input type="checkbox" ${d.enabled ? "checked" : ""} data-adm-change="ntf-rule-enabled" data-id="${esc(r.id)}">
            <span>${d.enabled ? "Включено" : "Выключено"}</span>
          </label>
        </div>

        <div class="adm-ntf-rule-grid">
          <div class="adm-ntf-rule-fields">
            ${leadInput}
            <label class="adm-ntf-field">
              <span class="small muted">Заголовок</span>
              <input type="text" class="adm-inp" maxlength="200" value="${esc(d.titleTemplate)}" data-adm-input="ntf-rule-title" data-id="${esc(r.id)}">
            </label>
            <label class="adm-ntf-field">
              <span class="small muted">Текст уведомления</span>
              <textarea class="adm-inp adm-ntf-textarea" rows="3" maxlength="2000" data-adm-input="ntf-rule-body" data-id="${esc(r.id)}">${esc(d.bodyTemplate)}</textarea>
            </label>
            ${phChips}
            ${btnInputs}
          </div>

          <div class="adm-ntf-rule-side">
            <div id="adm-ntf-rule-prev-${esc(r.id)}">${renderRulePreviewHTML(r, d, siteUrl)}</div>
            <div class="adm-ntf-rule-actions">
              <button type="button" class="btn sm" data-a="adm-ntf-rule-save" data-id="${esc(r.id)}">Сохранить</button>
              <button type="button" class="btn soft sm" data-a="adm-ntf-rule-test" data-id="${esc(r.id)}">Тест себе</button>
              ${(r.customized || d.dirty) ? `<button type="button" class="btn ghost sm" data-a="adm-ntf-rule-reset" data-id="${esc(r.id)}">Сбросить</button>` : ""}
            </div>
          </div>
        </div>
      </div>`;
    }).join("");

    return `${renderKpiSectionHTML(summary)}${statusBar}<div class="adm-ntf-rules-list">${cardsHTML}</div>`;
  }

  function renderBroadcastSubtabHTML(data, state) {
    const b = ensureBroadcastState(state);
    const summary = data.summary || {};
    const estCount = estimateAudienceCount(b.audience, summary);
    const isSelf = b.audience === "self";

    const audiences = [
      ["self", "Только себе (тест)"],
      ["expiring_24h", `Истекает подписка ≤ 24 ч (${Number(summary.expiring24hCount || 0)})`],
      ["expiring_72h", `Истекает подписка ≤ 72 ч (${Number(summary.expiring72hCount || 0)})`],
      ["paid", `Все с платной подпиской (${Number(summary.activePaidCount || 0)})`],
      ["free", `На бесплатном тарифе (${Number(summary.freeUsersCount || 0)})`],
      ["all", `Все пользователи (${Number(summary.totalUsersCount || 0)})`],
      ["user", "Конкретный пользователь (ID или телефон)"]
    ];

    const channels = [
      ["telegram", "Telegram"],
      ["site", "На сайте"],
      ["both", "Telegram + Сайт"]
    ];

    const submitArea = isSelf
      ? `<button type="button" class="btn" data-a="adm-ntf-bc-send"${b.busy ? " disabled" : ""}>${b.busy ? "Отправляем…" : "Отправить себе"}</button>`
      : b.armed
      ? `<div class="adm-ntf-confirm-box">
          <div class="small"><b>Подтвердите массовую отправку:</b> ${esc(audienceLabel(b.audience, summary))} · канал ${esc(b.channel === "both" ? "Telegram + Сайт" : (b.channel === "site" ? "На сайте" : "Telegram"))}.</div>
          <div class="adm-ntf-confirm-btns">
            <button type="button" class="btn" data-a="adm-ntf-bc-send"${b.busy ? " disabled" : ""}>${b.busy ? "Отправляем…" : `Подтвердить отправку (${estCount})`}</button>
            <button type="button" class="btn ghost sm" data-a="adm-ntf-bc-cancel"${b.busy ? " disabled" : ""}>Отмена</button>
          </div>
        </div>`
      : `<button type="button" class="btn" data-a="adm-ntf-bc-arm"${b.busy ? " disabled" : ""}>Отправить рассылку (${estCount})</button>`;

    const resultBanner = b.lastResult
      ? `<div class="adm-ntf-result-banner">
          <b>Последняя отправка:</b>
          <span class="num">Telegram: ${Number(b.lastResult.sentTelegram || 0)}${b.lastResult.failedTelegram ? ` (ошибок: ${b.lastResult.failedTelegram})` : ""}${b.lastResult.skippedTelegram ? `, отключили бот: ${b.lastResult.skippedTelegram}` : ""}</span>
          · <span>На сайте: ${b.lastResult.sitePublished ? "опубликовано" : "нет"}</span>
        </div>`
      : "";

    return `${renderKpiSectionHTML(summary)}
      <div class="adm-ntf-compose-grid">
        <div class="adm-section-card adm-ntf-compose-card">
          <h2 class="h3" style="margin:0">Новая рассылка</h2>
          <div class="adm-ntf-field">
            <span class="small muted">Канал доставки</span>
            <div class="adm-ntf-seg">
              ${channels.map(([id, lbl]) => `<button type="button" class="adm-ntf-seg-btn" data-a="adm-ntf-bc-channel" data-v="${esc(id)}" aria-pressed="${b.channel === id ? "true" : "false"}">${esc(lbl)}</button>`).join("")}
            </div>
          </div>

          <label class="adm-ntf-field">
            <span class="small muted">Кому отправить</span>
            <select class="adm-inp" data-adm-change="ntf-bc-audience">
              ${audiences.map(([id, lbl]) => `<option value="${esc(id)}"${b.audience === id ? " selected" : ""}>${esc(lbl)}</option>`).join("")}
            </select>
          </label>

          ${b.audience === "user" ? `<label class="adm-ntf-field">
            <span class="small muted">ID пользователя или телефон</span>
            <input type="text" class="adm-inp" maxlength="64" value="${esc(b.targetUser)}" data-adm-input="ntf-bc-target" placeholder="Например: 4 или +7 (914) 000-00-00">
          </label>` : ""}

          <label class="adm-ntf-field">
            <span class="small muted">Заголовок</span>
            <input type="text" class="adm-inp" maxlength="200" value="${esc(b.title)}" data-adm-input="ntf-bc-title" placeholder="Например: Напоминание о подписке Вектор ИИ">
          </label>

          <label class="adm-ntf-field">
            <span class="small muted">Текст уведомления</span>
            <textarea class="adm-inp adm-ntf-textarea" rows="4" maxlength="2000" data-adm-input="ntf-bc-body" placeholder="Текст сообщения, который увидит пользователь…">${esc(b.body)}</textarea>
          </label>

          <div class="adm-ntf-two-col">
            <label class="adm-ntf-field">
              <span class="small muted">Текст кнопки (необязательно)</span>
              <input type="text" class="adm-inp" maxlength="64" value="${esc(b.buttonText)}" data-adm-input="ntf-bc-btntext" placeholder="Открыть тарифы">
            </label>
            <label class="adm-ntf-field">
              <span class="small muted">Ссылка кнопки (https:// или /путь)</span>
              <input type="text" class="adm-inp" maxlength="500" value="${esc(b.buttonUrl)}" data-adm-input="ntf-bc-btnurl" placeholder="/teacher-agent">
            </label>
          </div>

          <label class="adm-ntf-check">
            <input type="checkbox" ${b.respectMute ? "checked" : ""}${isSelf ? " disabled" : ""} data-adm-change="ntf-bc-respect">
            <span>${isSelf ? "Тест себе всегда доставляется, даже если уведомления бота выключены" : "Учитывать отключение уведомлений в Telegram-боте"}</span>
          </label>

          <div class="adm-ntf-compose-actions">${submitArea}</div>
          ${resultBanner}
        </div>

        <div class="adm-section-card adm-ntf-compose-preview-card">
          <h2 class="h3" style="margin:0">Как увидит пользователь</h2>
          <div id="adm-ntf-bc-preview" class="adm-ntf-bc-preview">${renderBroadcastPreviewHTML(b)}</div>
        </div>
      </div>`;
  }

  function renderHistorySubtabHTML(data) {
    const campaigns = Array.isArray(data.campaigns) ? data.campaigns : [];
    const reminders = Array.isArray(data.recentReminders) ? data.recentReminders : [];

    const campHTML = campaigns.length
      ? `<div class="adm-table-wrap"><table class="adm-table">
          <thead><tr>
            <th>Дата</th><th>Канал</th><th>Аудитория</th><th>Сообщение</th><th>Доставка</th><th>Автор</th>
          </tr></thead>
          <tbody>
            ${campaigns.map((c) => `<tr>
              <td class="num small">${esc(fmtDateTime(c.createdAt))}</td>
              <td>${channelBadgeHTML(c.channel)}</td>
              <td class="small">${esc(audienceLabel(c.audience))}</td>
              <td>
                <div class="adm-ntf-hist-msg">
                  <b>${esc(c.title || "—")}</b>
                  <span class="small muted">${esc(String(c.body || "").slice(0, 140))}${String(c.body || "").length > 140 ? "…" : ""}</span>
                </div>
              </td>
              <td class="num small">${Number(c.sentCount || 0)} / ${Number(c.recipientsTotal || 0)}${c.failedCount ? ` <span style="color:var(--bad)">(ош. ${c.failedCount})</span>` : ""}</td>
              <td class="small muted">${esc(c.createdBy || "admin")}</td>
            </tr>`).join("")}
          </tbody>
        </table></div>`
      : `<div class="adm-empty"><b>Ручных рассылок пока не было</b></div>`;

    const remHTML = reminders.length
      ? `<div class="adm-table-wrap"><table class="adm-table">
          <thead><tr>
            <th>Отправлено</th><th>Триггер</th><th>Пользователь</th><th>Тариф</th><th>Истекает</th><th>Канал</th>
          </tr></thead>
          <tbody>
            ${reminders.map((r) => `<tr>
              <td class="num small">${esc(fmtDateTime(r.sentAt))}</td>
              <td><span class="adm-status">${esc(reminderKindLabel(r.kind))}</span></td>
              <td class="num small">${esc(r.ownerId || "—")}</td>
              <td class="small">${esc(r.planId || "—")}</td>
              <td class="num small">${esc(fmtDateTime(r.expiresAt))}</td>
              <td>${channelBadgeHTML(r.channel)}</td>
            </tr>`).join("")}
          </tbody>
        </table></div>`
      : `<div class="adm-empty"><b>Авто-напоминания о подписке ещё не отправлялись</b></div>`;

    return `<div class="adm-section-card">
        <div class="row between"><h2 class="h3" style="margin:0">История ручных рассылок</h2><span class="small muted num">${campaigns.length}</span></div>
        ${campHTML}
      </div>
      <div class="adm-section-card">
        <div class="row between"><h2 class="h3" style="margin:0">Отправленные авто-напоминания</h2><span class="small muted num">${reminders.length}</span></div>
        ${remHTML}
      </div>`;
  }

  function render(ctx) {
    const { state, sectionHeaderHTML, subTabsHTML, renderLoadingOrError } = ctx;
    const data = state && state.data ? state.data.notifications : null;
    const head = sectionHeaderHTML("Админ-панель · Уведомления", "Уведомления и напоминания", "admin-notifications");
    const tabs = subTabsHTML("admin-notifications", [
      ["rules", "Авто-напоминания"],
      ["broadcast", "Рассылка"],
      ["history", "История"]
    ]);
    if (!data) {
      return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("notifications", "Нажмите «Обновить» для загрузки уведомлений")}</div>`;
    }
    const sub = (state.subTabs && state.subTabs["admin-notifications"]) || "rules";
    let bodyHTML = "";
    if (sub === "broadcast") {
      bodyHTML = renderBroadcastSubtabHTML(data, state);
    } else if (sub === "history") {
      bodyHTML = renderHistorySubtabHTML(data);
    } else {
      bodyHTML = renderRulesSubtabHTML(data, state);
    }
    return `<div class="adm-wrap">${head}${tabs}${bodyHTML}</div>`;
  }

  function updateRulePreviewDom(ruleId, state) {
    const doc = root.document;
    const box = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-ntf-rule-prev-" + ruleId) : null;
    if (!box) return;
    const data = state && state.data ? state.data.notifications : null;
    const rules = data && Array.isArray(data.rules) ? data.rules : [];
    const rule = rules.find((r) => r.id === ruleId);
    const draft = state.ntfRules && state.ntfRules[ruleId];
    if (rule && draft) {
      box.innerHTML = renderRulePreviewHTML(rule, draft, data.siteUrl || "");
    }
  }

  function updateBroadcastPreviewDom(state) {
    const doc = root.document;
    const box = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-ntf-bc-preview") : null;
    if (!box) return;
    box.innerHTML = renderBroadcastPreviewHTML(ensureBroadcastState(state));
  }

  function registerActions(ACTIONS, state, deps) {
    if (!ACTIONS) return;
    const getApi = () => (deps && typeof deps.apiAdmin === "function" ? deps.apiAdmin() : (EGE.api && EGE.api.admin));
    const notify = (msg, opts) => { if (deps && typeof deps.toast === "function") deps.toast(msg, opts); };
    const fmtErr = (e) => (deps && typeof deps.errText === "function" ? deps.errText(e) : String((e && e.message) || e || "Ошибка"));
    const rerender = () => { if (deps && typeof deps.scheduleRender === "function") deps.scheduleRender(); };

    ACTIONS["adm-ntf-insert-ph"] = (el) => {
      const id = el && el.dataset ? el.dataset.id : "";
      const token = el && el.dataset ? el.dataset.v : "";
      if (!id || !token) return;
      const data = state && state.data ? state.data.notifications : null;
      const rule = data && Array.isArray(data.rules) ? data.rules.find((r) => r.id === id) : null;
      if (!rule) return;
      const draft = ensureRuleDraft(state, rule);
      const cur = String(draft.bodyTemplate || "");
      draft.bodyTemplate = cur && !/\s$/.test(cur) ? (cur + " " + token) : (cur + token);
      draft.dirty = true;
      updateRulePreviewDom(id, state);
      rerender();
    };

    ACTIONS["adm-ntf-rule-save"] = async (el) => {
      const id = el && el.dataset ? el.dataset.id : "";
      const api = getApi();
      const data = state && state.data ? state.data.notifications : null;
      const rule = data && Array.isArray(data.rules) ? data.rules.find((r) => r.id === id) : null;
      if (!id || !rule || !api || typeof api.saveNotificationRule !== "function") return;
      const draft = ensureRuleDraft(state, rule);
      try {
        const res = await api.saveNotificationRule(id, {
          enabled: !!draft.enabled,
          leadHours: Number(draft.leadHours || 0),
          titleTemplate: String(draft.titleTemplate || "").trim(),
          bodyTemplate: String(draft.bodyTemplate || "").trim(),
          buttonText: String(draft.buttonText || "").trim(),
          buttonUrl: String(draft.buttonUrl || "").trim()
        });
        if (res && Array.isArray(res.rules) && state.data.notifications) {
          state.data.notifications.rules = res.rules;
          syncRuleDraftFromServer(state, res.rules);
        }
        notify("Правило уведомлений сохранено");
        rerender();
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      }
    };

    ACTIONS["adm-ntf-rule-test"] = async (el) => {
      const id = el && el.dataset ? el.dataset.id : "";
      const api = getApi();
      const data = state && state.data ? state.data.notifications : null;
      const rule = data && Array.isArray(data.rules) ? data.rules.find((r) => r.id === id) : null;
      if (!id || !rule || !api || typeof api.sendNotification !== "function") return;
      const draft = ensureRuleDraft(state, rule);
      const vars = buildSampleVars(data.siteUrl || "");
      const title = applyPlaceholders(draft.titleTemplate, vars).trim();
      const body = applyPlaceholders(draft.bodyTemplate, vars).trim();
      const buttonText = rule.channel === "site" ? "" : applyPlaceholders(draft.buttonText, vars).trim();
      const buttonUrl = rule.channel === "site" ? "" : applyPlaceholders(draft.buttonUrl, vars).trim();
      const channel = rule.channel === "site" ? "site" : "telegram";
      try {
        await api.sendNotification({
          channel,
          audience: "self",
          title,
          body,
          buttonText,
          buttonUrl,
          respectMute: false
        });
        notify(channel === "site" ? "Тест опубликован (уведомление на сайте)" : "Тест отправлен вам в Telegram");
        if (deps && typeof deps.loadTabData === "function") deps.loadTabData("admin-notifications", true);
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      }
    };

    ACTIONS["adm-ntf-rule-reset"] = async (el) => {
      const id = el && el.dataset ? el.dataset.id : "";
      const api = getApi();
      if (!id || !api || typeof api.resetNotificationRule !== "function") return;
      try {
        const res = await api.resetNotificationRule(id);
        if (res && Array.isArray(res.rules) && state.data.notifications) {
          state.data.notifications.rules = res.rules;
          syncRuleDraftFromServer(state, res.rules);
        }
        notify("Правило сброшено к стандартному виду");
        rerender();
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      }
    };

    ACTIONS["adm-ntf-reset-all"] = async () => {
      const api = getApi();
      if (!api || typeof api.resetNotificationRule !== "function") return;
      try {
        const res = await api.resetNotificationRule("all");
        if (res && Array.isArray(res.rules) && state.data.notifications) {
          state.data.notifications.rules = res.rules;
          syncRuleDraftFromServer(state, res.rules);
        }
        notify("Все правила сброшены по умолчанию");
        rerender();
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      }
    };

    ACTIONS["adm-ntf-run-reminders"] = async () => {
      const api = getApi();
      if (!api || typeof api.runNotificationReminders !== "function") return;
      try {
        const res = await api.runNotificationReminders();
        if (state.data.notifications && res) {
          if (Array.isArray(res.recentReminders)) state.data.notifications.recentReminders = res.recentReminders;
          if (res.summary) state.data.notifications.summary = res.summary;
        }
        const sentCnt = (res && res.result && Array.isArray(res.result.subscriptionReminders))
          ? res.result.subscriptionReminders.length
          : Number((res && res.result && res.result.subscriptionRemindersCount) || 0);
        notify(`Проверка завершена: отправлено напоминаний ${sentCnt}`);
        rerender();
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      }
    };

    ACTIONS["adm-ntf-bc-channel"] = (el) => {
      const v = el && el.dataset ? el.dataset.v : "";
      if (!["telegram", "site", "both"].includes(v)) return;
      const b = ensureBroadcastState(state);
      b.channel = v;
      b.armed = false;
      rerender();
    };

    ACTIONS["adm-ntf-bc-arm"] = () => {
      const b = ensureBroadcastState(state);
      if (!String(b.body || "").trim()) {
        notify("Введите текст уведомления перед отправкой.", { tone: "bad" });
        return;
      }
      b.armed = true;
      rerender();
    };

    ACTIONS["adm-ntf-bc-cancel"] = () => {
      ensureBroadcastState(state).armed = false;
      rerender();
    };

    ACTIONS["adm-ntf-bc-send"] = async () => {
      const api = getApi();
      if (!api || typeof api.sendNotification !== "function") return;
      const b = ensureBroadcastState(state);
      if (!String(b.body || "").trim()) {
        notify("Введите текст уведомления.", { tone: "bad" });
        return;
      }
      b.busy = true;
      b.armed = false;
      rerender();
      try {
        const res = await api.sendNotification({
          channel: b.channel,
          audience: b.audience,
          targetUser: b.audience === "user" ? String(b.targetUser || "").trim() : "",
          title: String(b.title || "").trim(),
          body: String(b.body || "").trim(),
          buttonText: String(b.buttonText || "").trim(),
          buttonUrl: String(b.buttonUrl || "").trim(),
          respectMute: b.audience === "self" ? false : !!b.respectMute
        });
        b.lastResult = res || null;
        if (res && res.campaign && state.data.notifications) {
          const prev = Array.isArray(state.data.notifications.campaigns) ? state.data.notifications.campaigns : [];
          state.data.notifications.campaigns = [res.campaign].concat(prev).slice(0, 50);
        }
        notify(`Рассылка выполнена (Telegram: ${Number((res && res.sentTelegram) || 0)})`);
        if (deps && typeof deps.loadTabData === "function") deps.loadTabData("admin-notifications", true);
      } catch (e) {
        notify(fmtErr(e), { tone: "bad" });
      } finally {
        b.busy = false;
        rerender();
      }
    };
  }

  function registerForms() {
    // Формы отправляются через ACTIONS и data-adm-input/data-adm-change для сохранения фокуса.
  }

  function handleInput(el, state) {
    if (!el || !el.dataset) return false;
    const kind = String(el.dataset.admInput || "");
    if (!kind.startsWith("ntf-")) return false;
    const val = String(el.value || "");

    if (kind.startsWith("ntf-rule-")) {
      const id = String(el.dataset.id || "").trim();
      const data = state && state.data ? state.data.notifications : null;
      const rule = data && Array.isArray(data.rules) ? data.rules.find((r) => r.id === id) : null;
      if (!id || !rule) return false;
      const draft = ensureRuleDraft(state, rule);
      if (kind === "ntf-rule-lead") draft.leadHours = val;
      else if (kind === "ntf-rule-title") draft.titleTemplate = val;
      else if (kind === "ntf-rule-body") draft.bodyTemplate = val;
      else if (kind === "ntf-rule-btntext") draft.buttonText = val;
      else if (kind === "ntf-rule-btnurl") draft.buttonUrl = val;
      draft.dirty = true;
      updateRulePreviewDom(id, state);
      return true;
    }

    if (kind.startsWith("ntf-bc-")) {
      const b = ensureBroadcastState(state);
      if (kind === "ntf-bc-target") b.targetUser = val;
      else if (kind === "ntf-bc-title") b.title = val;
      else if (kind === "ntf-bc-body") b.body = val;
      else if (kind === "ntf-bc-btntext") b.buttonText = val;
      else if (kind === "ntf-bc-btnurl") b.buttonUrl = val;
      b.armed = false;
      updateBroadcastPreviewDom(state);
      return true;
    }
    return false;
  }

  function handleChange(el, state, deps) {
    if (!el || !el.dataset) return false;
    const kind = String(el.dataset.admChange || "");
    if (!kind.startsWith("ntf-")) return false;
    const rerender = () => { if (deps && typeof deps.scheduleRender === "function") deps.scheduleRender(); };

    if (kind === "ntf-rule-enabled") {
      const id = String(el.dataset.id || "").trim();
      const data = state && state.data ? state.data.notifications : null;
      const rule = data && Array.isArray(data.rules) ? data.rules.find((r) => r.id === id) : null;
      if (!id || !rule) return false;
      const draft = ensureRuleDraft(state, rule);
      draft.enabled = !!el.checked;
      draft.dirty = true;
      rerender();
      return true;
    }

    if (kind === "ntf-bc-audience") {
      const b = ensureBroadcastState(state);
      b.audience = String(el.value || "self");
      b.armed = false;
      rerender();
      return true;
    }

    if (kind === "ntf-bc-respect") {
      const b = ensureBroadcastState(state);
      b.respectMute = !!el.checked;
      return true;
    }

    return false;
  }

  EGE._adminNotifications = {
    render,
    registerActions,
    registerForms,
    handleInput,
    handleChange,
    applyPlaceholders,
    syncRuleDraftFromServer
  };
})();
