/* Web-админ-панель «Вектор» (/admin): отдельная авторизация по телефону через Telegram-бота + 6 разделов управления. */
(function () {
  "use strict";

  const root = typeof globalThis !== "undefined" ? globalThis : window;
  const EGE = (root.EGE = root.EGE || {});
  const views = (EGE.views = EGE.views || {});

  function _admReq(path, opts) {
    if (EGE.api && typeof EGE.api.request === "function") return EGE.api.request(path, opts);
    return Promise.reject(new Error("API client unavailable"));
  }
  function _admQuery(params) {
    if (!params || typeof params !== "object") return "";
    const parts = [];
    Object.keys(params).forEach((k) => {
      const v = params[k];
      if (v === undefined || v === null || v === "") return;
      parts.push(encodeURIComponent(k) + "=" + encodeURIComponent(String(v)));
    });
    return parts.length ? ("?" + parts.join("&")) : "";
  }
  function _admResolveUrl(path) {
    const clean = path.startsWith("/") ? path : ("/" + path);
    const base = EGE.api && typeof EGE.api.getBaseUrl === "function" ? EGE.api.getBaseUrl() : "";
    return base ? (base + clean) : clean;
  }
  if (EGE.api && !EGE.api.admin) {
    EGE.api.admin = {
      authStatus() { return _admReq("/api/admin/auth/status", { method: "GET" }); },
      authPhoneStart(payload) { return _admReq("/api/admin/auth/phone/start", { method: "POST", body: payload || {} }); },
      authPhoneVerify(payload) { return _admReq("/api/admin/auth/phone/verify", { method: "POST", body: payload || {} }); },
      authBotSessionStatus(token) { return _admReq("/api/admin/auth/bot-session/" + encodeURIComponent(token), { method: "GET" }); },
      authBotSessionComplete(token) { return _admReq("/api/admin/auth/bot-session/" + encodeURIComponent(token) + "/complete", { method: "POST", body: {} }); },
      authLogout() { return _admReq("/api/admin/auth/logout", { method: "POST", body: {} }); },
      ping() { return _admReq("/api/admin/ping", { method: "GET" }); },
      overview() { return _admReq("/api/admin/overview", { method: "GET" }); },
      architecture() { return _admReq("/api/admin/architecture", { method: "GET" }); },
      aiGateway() { return _admReq("/api/admin/ai-gateway", { method: "GET" }); },
      aiAnalytics(params) { return _admReq("/api/admin/ai-analytics" + _admQuery(params), { method: "GET" }); },
      planLimits() { return _admReq("/api/admin/plan-limits", { method: "GET" }); },
      setPlanLimit(planId, payload) { return _admReq("/api/admin/plan-limits/" + encodeURIComponent(planId), { method: "POST", body: payload || {} }); },
      resetPlanLimits(planId) { return _admReq("/api/admin/plan-limits/reset", { method: "POST", body: { planId: planId || "all" } }); },
      setPricingSettings(payload) { return _admReq("/api/admin/pricing-settings", { method: "POST", body: payload || {} }); },
      refreshCbrRate(switchToCbr) { return _admReq("/api/admin/pricing-settings/refresh-cbr", { method: "POST", body: { switchToCbr: switchToCbr !== false } }); },
      resetPricingSettings() { return _admReq("/api/admin/pricing-settings/reset", { method: "POST", body: {} }); },
      modelPrices() { return _admReq("/api/admin/model-prices", { method: "GET" }); },
      setModelPrice(modelId, payload) {
        const clean = String(modelId || "").split("/").map(encodeURIComponent).join("/");
        return _admReq("/api/admin/model-prices/" + clean, { method: "POST", body: payload || {} });
      },
      resetModelPrices(modelId) { return _admReq("/api/admin/model-prices/reset", { method: "POST", body: { modelId: modelId || "all" } }); },
      aiModels() { return _admReq("/api/admin/ai-models", { method: "GET" }); },
      aiModelPreview(modelId) { return _admReq("/api/admin/ai-models/preview", { method: "POST", body: { modelId: modelId || "" } }); },
      aiModelUpsert(payload) { return _admReq("/api/admin/ai-models", { method: "POST", body: payload || {} }); },
      aiModelToggle(modelId, enabled) {
        const body = (modelId && typeof modelId === "object")
          ? { modelId: modelId.modelId || "", enabled: !!modelId.enabled }
          : { modelId: modelId || "", enabled: !!enabled };
        return _admReq("/api/admin/ai-models/toggle", { method: "POST", body });
      },
      aiModelSync(disableMissing) {
        const flag = (disableMissing && typeof disableMissing === "object")
          ? !!disableMissing.disableMissing
          : !!disableMissing;
        return _admReq("/api/admin/ai-models/sync", { method: "POST", body: { disableMissing: flag } });
      },
      aiModelDelete(modelId) {
        const clean = String(modelId || "").split("/").map(encodeURIComponent).join("/");
        return _admReq("/api/admin/ai-models/" + clean, { method: "DELETE" });
      },
      aiKeys(params) { return _admReq("/api/admin/ai-keys" + _admQuery(params), { method: "GET" }); },
      aiKeysPreview(payload) { return _admReq("/api/admin/ai-keys/preview", { method: "POST", body: payload || {} }); },
      aiKeysAdd(payload) { return _admReq("/api/admin/ai-keys", { method: "POST", body: payload || {} }); },
      aiKeyProbe(keyId) { return _admReq("/api/admin/ai-keys/" + encodeURIComponent(keyId) + "/probe", { method: "POST", body: {} }); },
      aiKeyTrash(keyId, reason) { return _admReq("/api/admin/ai-keys/" + encodeURIComponent(keyId) + "/trash", { method: "POST", body: { reason: reason || "" } }); },
      aiKeyRestore(keyId) { return _admReq("/api/admin/ai-keys/" + encodeURIComponent(keyId) + "/restore", { method: "POST", body: {} }); },
      aiKeyDelete(keyId) { return _admReq("/api/admin/ai-keys/" + encodeURIComponent(keyId), { method: "DELETE" }); },
      aiKeysClearTrash(pool) {
        const q = pool && pool !== "all" ? _admQuery({ pool }) : "";
        return _admReq("/api/admin/ai-keys/trash/clear" + q, { method: "POST", body: {} });
      },
      users(limit) { return _admReq("/api/admin/users" + _admQuery({ limit }), { method: "GET" }); },
      setUserRole(userId, roleOrRoles) {
        const body = Array.isArray(roleOrRoles) ? { roles: roleOrRoles } : { role: roleOrRoles };
        return _admReq("/api/admin/users/" + encodeURIComponent(userId) + "/role", { method: "POST", body });
      },
      setUserSubscription(userId, payload) {
        return _admReq("/api/admin/users/" + encodeURIComponent(userId) + "/subscription", { method: "POST", body: payload || {} });
      },
      setUserAiQuota(userId, payload) {
        return _admReq("/api/admin/users/" + encodeURIComponent(userId) + "/ai-quota", { method: "POST", body: payload || {} });
      },
      adjustUserBalance(userId, payload) {
        return _admReq("/api/admin/users/" + encodeURIComponent(userId) + "/balance", { method: "POST", body: payload || {} });
      },
      moderateUser(userId, payload) {
        return _admReq("/api/admin/users/" + encodeURIComponent(userId) + "/moderate", { method: "POST", body: payload || {} });
      },
      tutors(limit) { return _admReq("/api/admin/tutors" + _admQuery({ limit }), { method: "GET" }); },
      moderateTutor(tutorId, payload) { return _admReq("/api/admin/tutors/" + encodeURIComponent(tutorId) + "/moderate", { method: "POST", body: payload || {} }); },
      tutorApplications(status, limit) { return _admReq("/api/admin/tutor-applications" + _admQuery({ status, limit }), { method: "GET" }); },
      reviewTutorApplication(appId, payload) { return _admReq("/api/admin/tutor-applications/" + encodeURIComponent(appId) + "/review", { method: "POST", body: payload || {} }); },
      verifications(status, limit) { return _admReq("/api/admin/verifications" + _admQuery({ status, limit }), { method: "GET" }); },
      reviewVerification(verificationId, payload) { return _admReq("/api/admin/verifications/" + encodeURIComponent(verificationId) + "/review", { method: "POST", body: payload || {} }); },
      verificationFileUrl(verificationId) { return _admResolveUrl("/api/admin/verifications/" + encodeURIComponent(verificationId) + "/file"); },
      requests(limit) { return _admReq("/api/admin/requests" + _admQuery({ limit }), { method: "GET" }); },
      setRequestStatus(reqId, status) { return _admReq("/api/admin/requests/" + encodeURIComponent(reqId) + "/status", { method: "POST", body: { status } }); },
      disputes(limit) { return _admReq("/api/admin/disputes" + _admQuery({ limit }), { method: "GET" }); },
      resolveDispute(disputeId, payload) { return _admReq("/api/admin/disputes/" + encodeURIComponent(disputeId) + "/resolve", { method: "POST", body: payload || {} }); },
      payouts(limit) { return _admReq("/api/admin/payouts" + _admQuery({ limit }), { method: "GET" }); },
      setPayoutStatus(payoutId, status) { return _admReq("/api/admin/payouts/" + encodeURIComponent(payoutId) + "/status", { method: "POST", body: { status } }); },
      dispatchPayout(payoutId, payload) { return _admReq("/api/admin/payouts/" + encodeURIComponent(payoutId) + "/dispatch", { method: "POST", body: payload || {} }); },
      syncPayout(payoutId) { return _admReq("/api/admin/payouts/" + encodeURIComponent(payoutId) + "/sync", { method: "POST", body: {} }); },
      registerPayoutNpd(payoutId, payload) { return _admReq("/api/admin/payouts/" + encodeURIComponent(payoutId) + "/npd-register", { method: "POST", body: payload || {} }); },
      cancelPayoutNpd(payoutId, reason) { return _admReq("/api/admin/payouts/" + encodeURIComponent(payoutId) + "/npd-cancel", { method: "POST", body: { reason: reason || "Чек сформирован ошибочно" } }); },
      npdReceipts(tutorId, limit) { return _admReq("/api/admin/npd-receipts" + _admQuery({ tutor_id: tutorId, limit }), { method: "GET" }); },
      payments(status, limit) { return _admReq("/api/admin/payments" + _admQuery({ status, limit }), { method: "GET" }); },
      syncPayment(intentId) { return _admReq("/api/admin/payments/" + encodeURIComponent(intentId) + "/sync", { method: "POST", body: {} }); },
      createPaymentRefund(intentId, payload) { return _admReq("/api/admin/payments/" + encodeURIComponent(intentId) + "/refund", { method: "POST", body: payload || {} }); },
      refunds(status, limit) { return _admReq("/api/admin/refunds" + _admQuery({ status, limit }), { method: "GET" }); },
      dispatchRefund(refundId, reviewNote) { return _admReq("/api/admin/refunds/" + encodeURIComponent(refundId) + "/dispatch", { method: "POST", body: { reviewNote: reviewNote || "" } }); },
      syncRefund(refundId) { return _admReq("/api/admin/refunds/" + encodeURIComponent(refundId) + "/sync", { method: "POST", body: {} }); },
      rejectRefund(refundId, reviewNote) { return _admReq("/api/admin/refunds/" + encodeURIComponent(refundId) + "/reject", { method: "POST", body: { reviewNote: reviewNote || "" } }); },
      feedback(kind, status, limit) { return _admReq("/api/admin/feedback" + _admQuery({ kind, status, limit }), { method: "GET" }); },
      reviewFeedback(ticketId, payload) { return _admReq("/api/admin/feedback/" + encodeURIComponent(ticketId) + "/review", { method: "POST", body: payload || {} }); },
      feedbackFileUrl(ticketId, assetId) { return _admResolveUrl("/api/admin/feedback/" + encodeURIComponent(ticketId) + "/files/" + encodeURIComponent(assetId)); },
      supportThreads(params) { return _admReq("/api/admin/support/threads" + _admQuery(params), { method: "GET" }); },
      supportMessages(threadId, limit) { return _admReq("/api/admin/support/threads/" + encodeURIComponent(threadId) + "/messages" + _admQuery({ limit }), { method: "GET" }); },
      supportSend(threadId, payloadOrFormData) {
        return _admReq("/api/admin/support/threads/" + encodeURIComponent(threadId) + "/messages", {
          method: "POST",
          body: payloadOrFormData || {}
        });
      },
      supportStatus(threadId, status) {
        return _admReq("/api/admin/support/threads/" + encodeURIComponent(threadId) + "/status", {
          method: "POST",
          body: { status }
        });
      },
      outbox(limit) { return _admReq("/api/admin/outbox" + _admQuery({ limit }), { method: "GET" }); },
      schedulerStatus() { return _admReq("/api/admin/scheduler", { method: "GET" }); },
      runScheduler() { return _admReq("/api/admin/scheduler/run", { method: "POST", body: {} }); },
      opsStatus() { return _admReq("/api/admin/ops", { method: "GET" }); },
      runBackup() { return _admReq("/api/admin/backups/run", { method: "POST", body: {} }); },
      backupSnapshots() { return _admReq("/api/admin/backups/snapshots", { method: "GET" }); },
      sendTestAlert() { return _admReq("/api/admin/monitoring/test-alert", { method: "POST", body: {} }); },
      whitelist() { return _admReq("/api/admin/whitelist", { method: "GET" }); },
      addWhitelist(payload) { return _admReq("/api/admin/whitelist", { method: "POST", body: payload || {} }); },
      removeWhitelist(phoneDigits) { return _admReq("/api/admin/whitelist/" + encodeURIComponent(phoneDigits), { method: "DELETE" }); },
      phoneSubscriptions() { return _admReq("/api/admin/phone-subscriptions", { method: "GET" }); },
      addPhoneSubscription(payload) { return _admReq("/api/admin/phone-subscriptions", { method: "POST", body: payload || {} }); },
      removePhoneSubscription(phoneDigits) { return _admReq("/api/admin/phone-subscriptions/" + encodeURIComponent(phoneDigits), { method: "DELETE" }); },
      deleteUser(userId) { return _admReq("/api/admin/users/" + encodeURIComponent(userId), { method: "DELETE" }); },
      blacklist(limit) { return _admReq("/api/admin/blacklist" + _admQuery({ limit }), { method: "GET" }); },
      addBlacklist(payload) { return _admReq("/api/admin/blacklist", { method: "POST", body: payload || {} }); },
      removeBlacklist(entryId) { return _admReq("/api/admin/blacklist/" + encodeURIComponent(entryId), { method: "DELETE" }); },
      notifications() { return _admReq("/api/admin/notifications", { method: "GET" }); },
      saveNotificationRule(ruleId, payload) { return _admReq("/api/admin/notifications/rules/" + encodeURIComponent(ruleId), { method: "POST", body: payload || {} }); },
      resetNotificationRule(ruleId) { return _admReq("/api/admin/notifications/rules/reset", { method: "POST", body: { ruleId: ruleId || "all" } }); },
      sendNotification(payload) { return _admReq("/api/admin/notifications/send", { method: "POST", body: payload || {} }); },
      runNotificationReminders() { return _admReq("/api/admin/notifications/run-reminders", { method: "POST", body: {} }); }
    };
  }

  const { esc = (s) => String(s || "") } = EGE.utils || {};
  const icon = (n) => (EGE.ui && typeof EGE.ui.icon === "function" ? EGE.ui.icon(n) : "");
  const tgSvg = () => (EGE.ui && EGE.ui.TELEGRAM_SVG) || "";
  const brandLockupHTML = (opts) => (
    EGE.ui && typeof EGE.ui.brandLockupHTML === "function"
      ? EGE.ui.brandLockupHTML(opts || {})
      : "<b>Вектор</b>"
  );

  let _ctx = {
    ui: null,
    store: null,
    toast: () => {},
    scheduleRender: () => {},
    renderModal: () => {},
    effectiveDark: () => true,
    onAdminAuthenticated: null,
    onAdminLoggedOut: null
  };

  let _pollTimer = null;
  let _pollInFlight = false;

  const state = {
    ready: false,
    authenticated: false,
    authMode: null,
    phone: "",
    user: null,
    botEnabled: false,
    botUsername: "",
    allowlistConfigured: false,
    auth: {
      step: "phone", // phone | code | bot_link
      phone: "",
      country: "RU",
      code: "",
      busy: false,
      error: "",
      deliveredViaBot: false,
      botAuthToken: "",
      botAuthDeepLink: "",
      botStatus: "pending"
    },
    subTabs: {
      "admin-disputes": "disputes",
      "admin-tutors": "catalog",
      "admin-finance": "payouts",
      "admin-users": "users",
      "admin-notifications": "rules",
      "admin-system": "ops",
      "admin-ai": "calls"
    },
    usersFiltersOpen: false,
    phoneSubCollapsed: false,
    filters: {
      disputeStatus: "all",
      requestStatus: "all",
      verStatus: "pending",
      appStatus: "all",
      payoutStatus: "all",
      paymentStatus: "all",
      refundStatus: "all",
      fbKind: "all",
      fbStatus: "all",
      userRole: "all",
      userPlan: "all",
      userLink: "all",
      aiWindow: "24h",
      aiModel: "all",
      aiCurrency: "rub",
      aiDistChart: "bar",
      aiDistMetric: "cost",
      aiBottomTab: "trend",
      aiActiveBucket: -1,
      searchQ: ""
    },
    loading: {},
    fetchSeq: {},
    errors: {},
    data: {
      overview: null,
      disputes: null,
      requests: null,
      tutors: null,
      verifications: null,
      applications: null,
      payouts: null,
      payments: null,
      refunds: null,
      npdReceipts: null,
      feedback: null,
      users: null,
      phoneSubscriptions: null,
      whitelist: null,
      blacklist: null,
      ops: null,
      architecture: null,
      scheduler: null,
      snapshots: null,
      outbox: null,
      aiAnalytics: null,
      notifications: null
    },
    drafts: {
      requestStatus: {},
      tutorTariff: {},
      payoutStatus: {},
      userRole: {},
      userRoles: {},
      userPlan: {},
      planLimits: {},
      modelPrices: {},
      pricingSettings: null,
      scopedPhone: {},
      phoneSubPlan: "pro",
      phoneSubNote: "",
      wlLabel: "",
      blReason: ""
    },
    aiVault: {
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
    },
    ntfRules: {},
    ntfBroadcast: {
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
    },
    modal: null
  };

  function apiAdmin() {
    return EGE.api && EGE.api.admin ? EGE.api.admin : null;
  }

  function toast(msg, opts) {
    if (typeof _ctx.toast === "function") _ctx.toast(msg, opts);
  }

  function scheduleRender(top) {
    if (typeof _ctx.scheduleRender === "function") _ctx.scheduleRender(top);
  }

  function renderModal() {
    if (typeof _ctx.renderModal === "function") _ctx.renderModal();
  }

  function fmtRub(val) {
    const n = Math.round(Number(val) || 0);
    return n.toLocaleString("ru-RU") + " ₽";
  }

  function fmtQuotaRubVal(val) {
    const num = Math.max(0, Math.round((Number(val) || 0) * 100) / 100);
    const digits = num > 0 && num < 10 && !Number.isInteger(num) ? (Math.abs(num * 10 - Math.round(num * 10)) < 1e-6 ? 1 : 2) : 0;
    return num.toLocaleString("ru-RU", { minimumFractionDigits: 0, maximumFractionDigits: digits });
  }

  function fmtQuotaResetShort(secRaw) {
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
  }

  const DEFAULT_QUOTA_RATIO = 5.75;

  function computeQuotaGrantRatio(m) {
    const curHas5 = Boolean(m && m.has5hLimit);
    const curL5 = Math.max(0, Number(m && m.limit5hRub) || 0);
    const curL7 = Math.max(0, Number(m && m.limit7dRub) || 0);
    const defHas5 = Boolean(m && (m.defaultHas5hLimit !== undefined ? m.defaultHas5hLimit : curHas5));
    const defL5 = Math.max(0, Number(m && m.defaultLimit5hRub) || 0);
    const defL7 = Math.max(0, Number(m && m.defaultLimit7dRub) || 0);
    if (curHas5 && curL5 > 0 && curL7 > 0) return curL7 / curL5;
    if (defHas5 && defL5 > 0 && defL7 > 0) return defL7 / defL5;
    return DEFAULT_QUOTA_RATIO;
  }

  function computeQuotaGrantPreview(m) {
    if (!m) return null;
    const rawAmt = String(m.grantAmount || "").trim().replace(",", ".");
    const amt = Number(rawAmt);
    const curHas5 = Boolean(m.has5hLimit);
    const curL5 = Math.max(0, Number(m.limit5hRub) || 0);
    const curL7 = Math.max(0, Number(m.limit7dRub) || 0);
    const rem5 = Math.max(0, Number(m.remaining5hRub) || 0);
    const rem7 = Math.max(0, Number(m.remaining7dRub) || 0);
    const used5 = Math.max(0, Number(m.used5hRub) || 0);
    const used7 = Math.max(0, Number(m.used7dRub) || 0);
    const ratio = computeQuotaGrantRatio(m);
    const isUnbounded5h = !curHas5 && curL7 > 0;
    const win = String(m.grantWindow || "7d").toLowerCase();
    const valid = Number.isFinite(amt) && amt > 0;
    if (!valid) {
      return { valid: false, ratio, curHas5, curL5, curL7, nextHas5: curHas5, nextL5: curL5, nextL7: curL7, delta5: 0, delta7: 0, nextRem5: rem5, nextRem7: rem7, resetNow: m.grantResetUsage !== false };
    }
    const r2 = (x) => Math.round(x * 100) / 100;
    let nextHas5 = curHas5;
    let delta5 = 0;
    let delta7 = 0;
    if (win === "pack") {
      const defHas5 = Boolean(m.defaultHas5hLimit !== undefined ? m.defaultHas5hLimit : curHas5);
      const defL5 = Math.max(0, Number(m.defaultLimit5hRub) || 0);
      const defL7 = Math.max(0, Number(m.defaultLimit7dRub) || 0);
      const base5 = defL5 > 0 ? defL5 : (curL5 > 0 ? curL5 : 80);
      const base7 = defL7 > 0 ? defL7 : (curL7 > 0 ? curL7 : 460);
      nextHas5 = isUnbounded5h ? false : (curHas5 || (curL5 <= 0 && curL7 <= 0) || defHas5);
      delta5 = nextHas5 ? r2(base5 * amt) : 0;
      delta7 = r2(base7 * amt);
    } else if (win === "5h") {
      if (isUnbounded5h) {
        nextHas5 = false;
        delta5 = 0;
        delta7 = r2(amt * ratio);
      } else {
        nextHas5 = true;
        delta5 = r2(amt);
        delta7 = r2(amt * ratio);
      }
    } else {
      nextHas5 = isUnbounded5h ? false : true;
      delta7 = r2(amt);
      delta5 = nextHas5 ? r2(amt / ratio) : 0;
    }
    const nextL5 = nextHas5 ? r2(Math.min(1_000_000, curL5 + delta5)) : 0;
    const nextL7 = r2(Math.min(10_000_000, curL7 + delta7));
    const resetNow = m.grantResetUsage !== false;
    const nextRem5 = nextHas5 ? (resetNow ? nextL5 : r2(Math.max(0, nextL5 - used5))) : 0;
    const nextRem7 = resetNow ? nextL7 : r2(Math.max(0, nextL7 - used7));
    return { valid: true, ratio, curHas5, curL5, curL7, nextHas5, nextL5, nextL7, delta5, delta7, nextRem5, nextRem7, resetNow };
  }

  function renderQuotaGrantPreviewHTML(m) {
    const p = computeQuotaGrantPreview(m);
    if (!p || !p.valid) {
      return `<div class="small muted">Введите сумму или выберите пакет — оба окна (5ч и 7д) увеличатся пропорционально (${esc(String(Math.round((p ? p.ratio : DEFAULT_QUOTA_RATIO) * 100) / 100))}×), текущий остаток не сгорит.</div>`;
    }
    const line5 = p.nextHas5
      ? `<span>5ч: <b>${esc(fmtQuotaRubVal(p.curL5))} → ${esc(fmtQuotaRubVal(p.nextL5))} ₽</b> <em class="adm-quota-delta">+${esc(fmtQuotaRubVal(p.delta5))} ₽</em></span>`
      : `<span>5ч: <b>без лимита</b></span>`;
    const line7 = `<span>7д: <b>${esc(fmtQuotaRubVal(p.curL7))} → ${esc(fmtQuotaRubVal(p.nextL7))} ₽</b> <em class="adm-quota-delta">+${esc(fmtQuotaRubVal(p.delta7))} ₽</em></span>`;
    const remNote = p.resetNow
      ? `Расход и таймеры сбросятся: доступно <b>100%</b> (${p.nextHas5 ? `5ч ${esc(fmtQuotaRubVal(p.nextRem5))} ₽ · ` : ""}7д ${esc(fmtQuotaRubVal(p.nextRem7))} ₽).`
      : `Текущий остаток не сгорит и вырастет на выданную сумму: доступно ${p.nextHas5 ? `5ч <b>${esc(fmtQuotaRubVal(p.nextRem5))} ₽</b> · ` : ""}7д <b>${esc(fmtQuotaRubVal(p.nextRem7))} ₽</b>.`;
    return `<div class="adm-quota-preview-lines num">${line5}<span class="adm-dot-sep" aria-hidden="true">·</span>${line7}</div><div class="small muted">${remNote}</div>`;
  }

  function renderUserAiQuotaCell(u, uLabel) {
    const q = u && u.aiQuota && typeof u.aiQuota === "object" ? u.aiQuota : null;
    const limBtnHTML = `<button type="button" class="adm-tbl-btn is-chip-action" data-a="adm-user-quota-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-from-tab="admin-users">± Лимиты</button>`;
    if (!q) {
      return `<div class="adm-quota-cell">
        <div class="adm-quota-head">
          <span class="small muted">Нет данных по квоте</span>
          <div class="adm-quota-head-acts">${limBtnHTML}</div>
        </div>
      </div>`;
    }
    const lim5 = Number(q.limit5hRub) || 0;
    const lim7 = Number(q.limit7dRub) || 0;
    const has5 = Boolean(q.has5hLimit) && lim5 > 0;
    const used5 = Number(q.used5hRub) || 0;
    const used7 = Number(q.used7dRub) || 0;
    const rem5 = q.remaining5hRub != null ? Number(q.remaining5hRub) : Math.max(0, lim5 - used5);
    const rem7 = q.remaining7dRub != null ? Number(q.remaining7dRub) : Math.max(0, lim7 - used7);
    const p5 = q.remaining5hPct != null ? Number(q.remaining5hPct) : 100;
    const p7 = q.remaining7dPct != null ? Number(q.remaining7dPct) : 100;
    const r5Sec = Number(q.resetIn5hSec) || 0;
    const r7Sec = Number(q.resetIn7dSec) || 0;
    const hasActiveUsage = used5 > 0 || used7 > 0 || r5Sec > 0 || r7Sec > 0;
    const resetBtnHTML = `<button type="button" class="adm-tbl-btn is-chip-action adm-quota-reset-btn${hasActiveUsage ? " is-has-usage" : ""}" data-a="adm-user-quota-reset-quick" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-from-tab="admin-users" title="Сбросить расход 5ч и 7д (вернуть 100% и обнулить таймеры)">↻ Сброс</button>`;
    const toneCls = (pct) => (pct <= 0 ? "is-bad" : (pct <= 25 ? "is-warn" : "is-ok"));
    const winRow = (winLabel, remVal, limVal, usedVal, pct, rSec) => {
      const eta = fmtQuotaResetShort(rSec);
      const tip = `Доступно: ${fmtQuotaRubVal(remVal)} из ${fmtQuotaRubVal(limVal)} ₽ · Потрачено: ${fmtQuotaRubVal(usedVal)} ₽${eta ? ` · Сброс через ${eta}` : ""}`;
      const wPct = Math.max(0, Math.min(100, pct));
      return `<div class="adm-quota-row" title="${esc(tip)}">
        <div class="adm-quota-row-top num">
          <span class="adm-quota-win">${winLabel}</span>
          <span class="adm-quota-nums"><b>${esc(fmtQuotaRubVal(remVal))}</b> <span class="muted">/ ${esc(fmtQuotaRubVal(limVal))} ₽</span></span>
          <span class="adm-quota-pct ${toneCls(pct)}">${pct}%</span>
        </div>
        <div class="adm-quota-bar" aria-hidden="true"><span class="adm-quota-bar-fill ${toneCls(pct)}" style="width:${wPct}%"></span></div>
        ${eta ? `<div class="adm-quota-reset num">↻ через ${esc(eta)}</div>` : ""}
      </div>`;
    };

    const customPill = q.isCustomQuota ? `<span class="adm-quota-custom-pill">Свой лимит</span>` : "";
    let bodyHTML = "";
    if (!has5 && lim7 <= 0) {
      bodyHTML = `<div class="small muted">${q.isCustomQuota ? "Без лимита (индивидуально)" : "Только бесплатные модели"}</div>`;
    } else {
      const fiveHtml = has5
        ? winRow("5ч", rem5, lim5, used5, p5, r5Sec)
        : `<div class="adm-quota-note num">5ч: без лимита</div>`;
      const sevenHtml = lim7 > 0 ? winRow("7д", rem7, lim7, used7, p7, r7Sec) : "";
      bodyHTML = `${fiveHtml}${sevenHtml}`;
    }

    return `<div class="adm-quota-cell">
      <div class="adm-quota-head">
        ${customPill || `<span class="small muted">Доступно сейчас</span>`}
        <div class="adm-quota-head-acts">${resetBtnHTML}${limBtnHTML}</div>
      </div>
      <div class="adm-quota-rows">${bodyHTML}</div>
    </div>`;
  }

  function fmtDate(raw) {
    if (!raw) return "—";
    const s = String(raw).trim();
    if (s.length >= 16 && s[10] === "T") return s.slice(0, 10) + " " + s.slice(11, 16);
    return s.slice(0, 19);
  }

  function fmtShortDate(raw) {
    const s = String(raw || "").trim();
    if (!s) return "";
    const ms = Date.parse(s);
    if (!Number.isFinite(ms)) return "";
    const d = new Date(ms);
    const dd = String(d.getUTCDate()).padStart(2, "0");
    const mm = String(d.getUTCMonth() + 1).padStart(2, "0");
    const yyyy = d.getUTCFullYear();
    return `${dd}.${mm}.${yyyy}`;
  }

  function addDaysYmd(days) {
    const dt = new Date(Date.now() + (Number(days) || 0) * 86400000);
    const yyyy = dt.getFullYear();
    const mm = String(dt.getMonth() + 1).padStart(2, "0");
    const dd = String(dt.getDate()).padStart(2, "0");
    return `${yyyy}-${mm}-${dd}`;
  }

  function errText(e) {
    if (!e) return "Ошибка запроса";
    if (e.message && typeof e.message === "string") return e.message;
    return "Ошибка сервера";
  }

  function stopBotPoll() {
    if (_pollTimer && typeof clearInterval === "function") {
      clearInterval(_pollTimer);
    }
    _pollTimer = null;
    _pollInFlight = false;
  }

  function startBotPoll(token) {
    stopBotPoll();
    if (!token || typeof setInterval !== "function") return;
    _pollTimer = setInterval(() => {
      checkBotSessionStatus(token);
    }, 2000);
  }

  async function checkBotSessionStatus(token) {
    const adm = apiAdmin();
    if (!adm || !token || _pollInFlight || state.authenticated) return;
    _pollInFlight = true;
    try {
      const st = await adm.authBotSessionStatus(token);
      if (!st || !st.ok) return;
      if (st.status === "expired") {
        stopBotPoll();
        state.auth.botStatus = "expired";
        state.auth.error = "Время ожидания истекло. Запросите новую ссылку.";
        scheduleRender();
        return;
      }
      if (st.status === "denied") {
        stopBotPoll();
        state.auth.botStatus = "denied";
        state.auth.error = st.error || "Этот номер телефона не входит в список администраторов.";
        scheduleRender();
        return;
      }
      if (st.status === "verified" || st.status === "completed") {
        stopBotPoll();
        await completeBotSession(token);
      }
    } catch (e) {
      /* игнорируем кратковременную ошибку сети во время поллинга */
    } finally {
      _pollInFlight = false;
    }
  }

  async function completeBotSession(token) {
    const adm = apiAdmin();
    if (!adm || !token) return;
    state.auth.busy = true;
    state.auth.error = "";
    scheduleRender();
    try {
      const res = await adm.authBotSessionComplete(token);
      await handleAuthSuccess(res);
    } catch (e) {
      state.auth.busy = false;
      state.auth.error = errText(e);
      scheduleRender();
    }
  }

  function loadInitialAdminTabs() {
    loadTabData("admin-overview", true);
    const rawView = _ctx.ui && _ctx.ui.view ? String(_ctx.ui.view) : "";
    const activeTab = rawView === "admin-tutors" ? "admin-users" : rawView;
    if (activeTab && activeTab !== "admin-overview" && activeTab.startsWith("admin-")) {
      loadTabData(activeTab, true);
    }
  }

  async function handleAuthSuccess(res) {
    stopBotPoll();
    state.authenticated = true;
    state.authMode = (res && res.authMode) || "admin_session";
    state.phone = (res && res.phone) || state.auth.phone || "";
    state.user = (res && res.user) || null;
    state.auth.busy = false;
    state.auth.error = "";
    state.auth.code = "";
    if (typeof _ctx.onAdminAuthenticated === "function") {
      await _ctx.onAdminAuthenticated(res);
    }
    loadInitialAdminTabs();
    scheduleRender(true);
  }

  function resetDataCache() {
    Object.keys(state.data).forEach((k) => { state.data[k] = null; });
    Object.keys(state.errors).forEach((k) => { state.errors[k] = ""; });
    Object.keys(state.loading).forEach((k) => { state.loading[k] = false; });
    state.modal = null;
  }

  async function init() {
    const adm = apiAdmin();
    if (!adm) {
      state.ready = true;
      scheduleRender();
      return;
    }
    try {
      const st = await adm.authStatus();
      state.ready = true;
      state.botEnabled = !!(st && st.botEnabled);
      state.botUsername = (st && st.botUsername) || "";
      state.allowlistConfigured = !!(st && st.allowlistConfigured);
      if (st && st.authenticated) {
        state.authenticated = true;
        state.authMode = st.authMode || "admin_session";
        state.phone = st.phone || "";
        state.user = st.user || null;
        if (typeof _ctx.onAdminAuthenticated === "function") {
          await _ctx.onAdminAuthenticated(st);
        }
        loadInitialAdminTabs();
      } else {
        state.authenticated = false;
        state.authMode = null;
        state.user = null;
      }
    } catch (e) {
      state.ready = true;
      state.authenticated = false;
    }
    if (typeof location !== "undefined" && location.search && location.search.includes("admin_auth_error=admin_phone_denied")) {
      state.auth.error = "Этот номер телефона не входит в список администраторов.";
      try {
        if (typeof history !== "undefined" && typeof history.replaceState === "function") {
          history.replaceState(null, "", "/admin" + (location.hash || ""));
        }
      } catch (e) { /* игнор */ }
    }
    scheduleRender();
  }

  async function logout() {
    stopBotPoll();
    const adm = apiAdmin();
    if (adm) {
      try { await adm.authLogout(); } catch (e) { /* игнор */ }
    }
    state.authenticated = false;
    state.authMode = null;
    state.phone = "";
    state.user = null;
    state.auth.step = "phone";
    state.auth.code = "";
    state.auth.error = "";
    state.auth.botAuthToken = "";
    state.auth.botAuthDeepLink = "";
    resetDataCache();
    if (typeof _ctx.onAdminLoggedOut === "function") {
      await _ctx.onAdminLoggedOut();
    }
    scheduleRender(true);
  }

  function setPhoneDraft(formatted, countryCode) {
    state.auth.phone = String(formatted || "");
    if (countryCode) state.auth.country = String(countryCode);
    state.auth.error = "";
  }

  function setScopedPhoneDraft(scope, formatted, countryCode) {
    const k = String(scope || "").trim();
    if (!k) return;
    if (!state.drafts.scopedPhone) state.drafts.scopedPhone = {};
    state.drafts.scopedPhone[k] = {
      phone: String(formatted || ""),
      country: String(countryCode || "RU")
    };
  }

  function adminPhoneInputHTML(scope, id, ariaLabel) {
    const d = (state.drafts.scopedPhone && state.drafts.scopedPhone[scope]) || {};
    if (EGE.phonePay && typeof EGE.phonePay.phoneFieldHTML === "function") {
      return EGE.phonePay.phoneFieldHTML({
        scope,
        id,
        name: "phone",
        label: "",
        value: d.phone || "",
        country: d.country || "RU",
        compact: true,
        extraAttrs: `required aria-label="${esc(ariaLabel || "Номер телефона")}"`
      });
    }
    return `<input type="tel" id="${esc(id)}" name="phone" class="adm-search-inp num" data-phone-scope="${esc(scope)}" value="${esc(d.phone || "+7 ")}" placeholder="+7 (999) 000-11-22" required aria-label="${esc(ariaLabel || "Номер телефона")}">`;
  }

  function readScopedPhoneSubmit(form, scope) {
    const pEl = form && form.querySelector ? form.querySelector("[name='phone']") : null;
    const raw = pEl ? String(pEl.value || "").trim() : "";
    const d = (state.drafts.scopedPhone && state.drafts.scopedPhone[scope]) || {};
    const pp = EGE.phonePay;
    const stCountry = (pp && typeof pp.getPhoneFieldState === "function")
      ? (pp.getPhoneFieldState(scope, d.country || "RU").country || "RU")
      : (d.country || "RU");
    if (pp && typeof pp.formatPhoneForCountry === "function") {
      const parsed = pp.formatPhoneForCountry(raw, stCountry);
      if (!parsed || !parsed.valid) {
        toast("Введите корректный номер телефона", { tone: "bad" });
        return null;
      }
      return {
        phone: parsed.formatted,
        country: (parsed.country && parsed.country.code) || stCountry
      };
    }
    const digits = raw.replace(/\D+/g, "");
    if (digits.length < 7) {
      toast("Введите корректный номер телефона", { tone: "bad" });
      return null;
    }
    return { phone: raw, country: stCountry };
  }

  async function submitPhoneStart(resend) {
    const adm = apiAdmin();
    if (!adm) return;
    const phoneInput = typeof document !== "undefined" && document.getElementById ? document.getElementById("adm-auth-phone") : null;
    const rawPhone = (phoneInput && phoneInput.value) ? phoneInput.value : state.auth.phone;
    state.auth.phone = String(rawPhone || "");
    const digits = state.auth.phone.replace(/\D+/g, "");
    if (digits.length < 7) {
      state.auth.error = "Введите корректный номер телефона администратора.";
      scheduleRender();
      return;
    }
    state.auth.busy = true;
    state.auth.error = "";
    scheduleRender();
    try {
      const res = await adm.authPhoneStart({
        phone: state.auth.phone,
        country: state.auth.country || "RU",
        resend: !!resend
      });
      state.auth.busy = false;
      state.auth.deliveredViaBot = !!(res && res.deliveredViaBot);
      state.auth.botAuthToken = (res && res.botAuthToken) || "";
      state.auth.botAuthDeepLink = (res && res.botAuthDeepLink) || "";
      if (res && res.botUsername) state.botUsername = String(res.botUsername);
      if (res && res.step === "bot_link") {
        state.auth.step = "bot_link";
        state.auth.botStatus = "pending";
        if (state.auth.botAuthToken) startBotPoll(state.auth.botAuthToken);
      } else {
        state.auth.step = "code";
        state.auth.code = "";
      }
      scheduleRender();
    } catch (e) {
      state.auth.busy = false;
      state.auth.error = errText(e);
      scheduleRender();
    }
  }

  async function submitCodeVerify() {
    const adm = apiAdmin();
    if (!adm) return;
    const codeInp = typeof document !== "undefined" && document.getElementById ? document.getElementById("adm-auth-code") : null;
    const rawCode = (codeInp && codeInp.value) ? codeInp.value : state.auth.code;
    const cleanCode = String(rawCode || "").replace(/\D+/g, "").slice(0, 4);
    state.auth.code = cleanCode;
    if (cleanCode.length !== 4) {
      state.auth.error = "Введите 4-значный код из Telegram-бота.";
      scheduleRender();
      return;
    }
    state.auth.busy = true;
    state.auth.error = "";
    scheduleRender();
    try {
      const res = await adm.authPhoneVerify({
        phone: state.auth.phone,
        country: state.auth.country || "RU",
        code: cleanCode
      });
      await handleAuthSuccess(res);
    } catch (e) {
      state.auth.busy = false;
      state.auth.error = errText(e);
      scheduleRender();
    }
  }

  async function fetchKey(key, fn, force) {
    if (!state.authenticated) return;
    if (!force && state.loading[key]) return;
    if (!force && state.data[key] !== null) return;
    state.fetchSeq = state.fetchSeq || {};
    const seq = (state.fetchSeq[key] = (state.fetchSeq[key] || 0) + 1);
    state.loading[key] = true;
    state.errors[key] = "";
    scheduleRender();
    try {
      const res = await fn();
      if (state.fetchSeq[key] !== seq) return;
      state.data[key] = res;
      state.errors[key] = "";
    } catch (e) {
      if (state.fetchSeq[key] !== seq) return;
      if (e && (e.status === 401 || e.status === 403)) {
        state.errors[key] = errText(e);
      } else {
        state.errors[key] = errText(e);
      }
    } finally {
      if (state.fetchSeq[key] === seq) {
        state.loading[key] = false;
        scheduleRender();
      }
    }
  }

  function activeKeysForTab(tabId) {
    const sub = state.subTabs[tabId];
    if (tabId === "admin-overview") return ["overview"];
    if (tabId === "admin-ai") return ["aiAnalytics"];
    if (tabId === "admin-notifications") return ["notifications"];
    if (tabId === "admin-disputes") return [sub === "requests" ? "requests" : "disputes"];
    if (tabId === "admin-tutors") {
      if (sub === "verifications") return ["verifications"];
      if (sub === "applications") return ["applications"];
      return ["tutors"];
    }
    if (tabId === "admin-finance") {
      if (sub === "payments") return ["payments"];
      if (sub === "refunds") return ["refunds"];
      if (sub === "npd") return ["npdReceipts"];
      return ["payouts"];
    }
    if (tabId === "admin-feedback") return ["feedback"];
    if (tabId === "admin-users") {
      if (sub === "verifications") return ["verifications"];
      if (sub === "applications") return ["applications"];
      if (sub === "whitelist") return ["whitelist"];
      if (sub === "blacklist") return ["blacklist"];
      return ["users", "phoneSubscriptions"];
    }
    if (tabId === "admin-system") {
      if (sub === "scheduler") return ["scheduler", "ops", "snapshots"];
      if (sub === "outbox") return ["outbox"];
      return ["ops", "architecture"];
    }
    return [];
  }

  function isTabLoading(tabId) {
    return activeKeysForTab(tabId).some((k) => !!state.loading[k]);
  }

  function loadTabData(tabId, force) {
    const adm = apiAdmin();
    if (!adm || !state.authenticated) return Promise.resolve();
    if (tabId === "admin-overview") {
      return fetchKey("overview", () => adm.overview(), force);
    }
    if (tabId === "admin-ai") {
      return fetchKey(
        "aiAnalytics",
        () => adm.aiAnalytics({ window: state.filters.aiWindow || "24h", model: state.filters.aiModel || "all" }),
        force
      );
    }
    if (tabId === "admin-notifications") {
      return fetchKey("notifications", () => adm.notifications(), force);
    }
    if (tabId === "admin-disputes") {
      const sub = state.subTabs["admin-disputes"] || "disputes";
      if (sub === "requests") return fetchKey("requests", () => adm.requests(200), force);
      return fetchKey("disputes", () => adm.disputes(200), force);
    }
    if (tabId === "admin-tutors") {
      const sub = state.subTabs["admin-tutors"] || "catalog";
      if (sub === "verifications") return fetchKey("verifications", () => adm.verifications(state.filters.verStatus, 200), force);
      if (sub === "applications") return fetchKey("applications", () => adm.tutorApplications(state.filters.appStatus, 200), force);
      return fetchKey("tutors", () => adm.tutors(200), force);
    }
    if (tabId === "admin-finance") {
      const sub = state.subTabs["admin-finance"] || "payouts";
      if (sub === "payments") return fetchKey("payments", () => adm.payments(state.filters.paymentStatus, 200), force);
      if (sub === "refunds") return fetchKey("refunds", () => adm.refunds(state.filters.refundStatus, 200), force);
      if (sub === "npd") return fetchKey("npdReceipts", () => adm.npdReceipts("", 200), force);
      return fetchKey("payouts", () => adm.payouts(200), force);
    }
    if (tabId === "admin-feedback") {
      return fetchKey("feedback", () => adm.feedback(state.filters.fbKind, state.filters.fbStatus, 200), force);
    }
    if (tabId === "admin-users") {
      const sub = state.subTabs["admin-users"] || "users";
      if (sub === "verifications") return fetchKey("verifications", () => adm.verifications(state.filters.verStatus, 200), force);
      if (sub === "applications") return fetchKey("applications", () => adm.tutorApplications(state.filters.appStatus, 200), force);
      if (sub === "whitelist") return fetchKey("whitelist", () => adm.whitelist(), force);
      if (sub === "blacklist") return fetchKey("blacklist", () => adm.blacklist(300), force);
      return Promise.all([
        fetchKey("users", () => adm.users(300), force),
        fetchKey("phoneSubscriptions", () => adm.phoneSubscriptions(), force)
      ]);
    }
    if (tabId === "admin-system") {
      const sub = state.subTabs["admin-system"] || "ops";
      if (sub === "scheduler") {
        return Promise.all([
          fetchKey("scheduler", () => adm.schedulerStatus(), force),
          fetchKey("ops", () => adm.opsStatus(), force),
          fetchKey("snapshots", () => adm.backupSnapshots(), force)
        ]);
      }
      if (sub === "outbox") {
        return fetchKey("outbox", () => adm.outbox(100), force);
      }
      return Promise.all([
        fetchKey("ops", () => adm.opsStatus(), force),
        fetchKey("architecture", () => adm.architecture(), force)
      ]);
    }
    return Promise.resolve();
  }

  function badgeCounts() {
    const kpi = (state.data.overview && state.data.overview.kpi) || {};
    const mApi = EGE.views && EGE.views.messenger;
    const msgSupportUnread = (mApi && typeof mApi.isAdminSupportLoaded === "function" && mApi.isAdminSupportLoaded())
      ? Number(mApi.getAdminSupportUnreadCount() || 0)
      : (kpi.openSupportCount !== undefined ? Number(kpi.openSupportCount || 0) : Number(kpi.newFeedbackCount || 0));
    return {
      disputes: Number(kpi.openDisputesCount) || 0,
      users: Number(kpi.newTutorApplicationsCount) || 0,
      tutors: Number(kpi.newTutorApplicationsCount) || 0,
      finance: Number(kpi.pendingRefundsCount) || 0,
      feedback: Number(kpi.newFeedbackCount) || 0,
      support: Math.max(0, Number(msgSupportUnread) || 0)
    };
  }

  function modBadge(status, labelOverride) {
    if (EGE.kit && typeof EGE.kit.adminModerationBadgeHTML === "function") {
      return EGE.kit.adminModerationBadgeHTML(status, labelOverride);
    }
    return `<span class="chip">${esc(labelOverride || status || "")}</span>`;
  }

  function statusBadgeHTML(rawStatus) {
    const s = String(rawStatus || "").toLowerCase();
    if (["approved", "verified", "succeeded", "completed", "accepted", "resolved", "published", "registered"].includes(s)) {
      return modBadge("verified", rawStatus);
    }
    if (["rejected", "declined", "failed", "canceled", "cancelled", "closed"].includes(s)) {
      return modBadge("declined", rawStatus);
    }
    if (["refunded"].includes(s)) return modBadge("frozen", rawStatus);
    if (["open", "new", "requested", "flagged"].includes(s)) return modBadge("flagged", rawStatus);
    return modBadge("pending", rawStatus || "pending");
  }

  function matchesSearch(haystackParts) {
    const q = String(state.filters.searchQ || "").trim().toLowerCase();
    if (!q) return true;
    return haystackParts.some((p) => String(p || "").toLowerCase().includes(q));
  }

  function renderAuthScreen() {
    const a = state.auth;
    const dark = typeof _ctx.effectiveDark === "function" ? _ctx.effectiveDark() : true;
    const botTag = state.botUsername ? `@${state.botUsername}` : "Telegram-бот Вектор";
    const phoneField = (EGE.phonePay && typeof EGE.phonePay.phoneFieldHTML === "function")
      ? EGE.phonePay.phoneFieldHTML({
          scope: "adm-phone",
          id: "adm-auth-phone",
          name: "phone",
          label: "",
          extraAttrs: 'aria-label="Номер телефона администратора"',
          value: a.phone,
          country: a.country || "RU",
          compact: false,
          dataD: "adm.phone"
        })
      : `<div class="field"><input id="adm-auth-phone" name="phone" type="tel" class="input" placeholder="+7 (999) 123-45-67" aria-label="Номер телефона администратора" value="${esc(a.phone)}"></div>`;

    let bodyHTML = "";
    if (a.step === "code") {
      bodyHTML = `<form class="adm-auth-card" data-f="adm-auth-verify">
        <h1 class="adm-auth-title">Код из Telegram</h1>
        <p class="adm-auth-sub">Для номера <b class="num">${esc(a.phone)}</b></p>
        <div class="field" style="margin:0">
          <input id="adm-auth-code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="4" class="adm-auth-code-inp" placeholder="••••" aria-label="4-значный код" value="${esc(a.code)}" data-adm-input="auth-code">
        </div>
        ${a.error ? `<div class="notice">${esc(a.error)}</div>` : ""}
        <div class="adm-auth-actions">
          <button type="submit" class="btn adm-auth-submit-btn"${a.busy ? " disabled" : ""}><span>${a.busy ? "Проверяем…" : "Войти"}</span></button>
          <div class="adm-auth-links">
            <button type="button" class="btn ghost sm" data-a="adm-auth-resend"${a.busy ? " disabled" : ""}>Код повторно</button>
            <button type="button" class="btn ghost sm" data-a="adm-auth-back">Другой номер</button>
          </div>
          ${a.botAuthDeepLink ? `<a class="btn ghost sm adm-auth-bot-link" href="${esc(a.botAuthDeepLink)}" target="_blank" rel="noopener"><span>Открыть ${esc(botTag)}</span><span class="adm-auth-tg-ico" aria-hidden="true">${tgSvg()}</span></a>` : ""}
        </div>
      </form>`;
    } else if (a.step === "bot_link") {
      bodyHTML = `<div class="adm-auth-card">
        <h1 class="adm-auth-title">Подтвердите в Telegram</h1>
        <p class="adm-auth-sub">Подтвердите номер <b class="num">${esc(a.phone)}</b> в боте.</p>
        <div class="adm-auth-bot-box">
          <div class="adm-auth-status-line">
            <span class="adm-pulse-dot" aria-hidden="true"></span>
            <span>${a.botStatus === "denied" ? "Доступ отклонён" : (a.botStatus === "expired" ? "Ссылка устарела" : "Ждём подтверждения…")}</span>
          </div>
          ${a.botAuthDeepLink
            ? `<a class="btn adm-auth-submit-btn" href="${esc(a.botAuthDeepLink)}" target="_blank" rel="noopener"><span>Открыть ${esc(botTag)}</span><span class="adm-auth-tg-ico" aria-hidden="true">${tgSvg()}</span></a>`
            : `<div class="small muted">Бот не настроен (TELEGRAM_BOT_USERNAME / TELEGRAM_BOT_TOKEN).</div>`}
        </div>
        ${a.error ? `<div class="notice">${esc(a.error)}</div>` : ""}
        <div class="adm-auth-actions">
          <div class="adm-auth-links">
            <button type="button" class="btn ghost sm" data-a="adm-auth-check-bot"${a.busy ? " disabled" : ""}>${a.busy ? "Проверяем…" : "Проверить"}</button>
            <button type="button" class="btn ghost sm" data-a="adm-auth-back">Другой номер</button>
          </div>
        </div>
      </div>`;
    } else {
      bodyHTML = `<form class="adm-auth-card" data-f="adm-auth-start">
        <h1 class="adm-auth-title">Вход в админ-панель</h1>
        ${phoneField}
        ${a.error ? `<div class="notice">${esc(a.error)}</div>` : ""}
        <div class="adm-auth-actions">
          <button type="submit" class="btn adm-auth-submit-btn"${a.busy ? " disabled" : ""}><span>${a.busy ? "Отправляем…" : "Подтвердить"}</span><span class="adm-auth-tg-ico" aria-hidden="true">${tgSvg()}</span></button>
        </div>
      </form>`;
    }

    return `<div class="adm-auth-shell">
      <div class="adm-auth-topbar">
        <div class="brand-lockup">${brandLockupHTML()}</div>
        <button type="button" class="icon-btn" data-a="theme-toggle" aria-label="${dark ? "Светлая тема" : "Тёмная тема"}" title="${dark ? "Светлая тема" : "Тёмная тема"}">${icon(dark ? "sun" : "moon")}</button>
      </div>
      ${bodyHTML}
    </div>`;
  }

  function sectionHeaderHTML(eyebrow, title, tabId, extraActionsHTML) {
    const busy = isTabLoading(tabId);
    return `<div class="adm-head">
      <div class="stack" style="gap:3px">
        <div class="eyebrow">${esc(eyebrow)}</div>
        <h1 class="h2" style="margin:0">${esc(title)}</h1>
      </div>
      <div class="adm-head-meta">
        ${extraActionsHTML || ""}
        <button type="button" class="adm-refresh-btn${busy ? " is-loading" : ""}" data-a="adm-refresh" data-v="${esc(tabId)}"${busy ? " disabled" : ""}>
          <svg class="adm-refresh-ico" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/></svg>
          <span>${busy ? "Обновляем…" : "Обновить"}</span>
        </button>
      </div>
    </div>`;
  }

  function renderLoadingOrError(key, emptyLabel) {
    if (state.errors[key]) {
      return `<div class="notice">${esc(state.errors[key])}</div>`;
    }
    if (state.loading[key] && state.data[key] === null) {
      return `<div class="adm-empty"><b>Загружаем данные…</b><span class="small">Обращаемся к Headless Admin API</span></div>`;
    }
    if (state.data[key] === null && emptyLabel) {
      return `<div class="adm-empty"><b>${esc(emptyLabel)}</b></div>`;
    }
    return "";
  }

  function renderOverview() {
    const ov = state.data.overview;
    const head = sectionHeaderHTML("Админ-панель · Обзор", "Сводка платформы", "admin-overview");
    if (!ov) {
      return `<div class="adm-wrap">${head}${renderLoadingOrError("overview", "Нажмите «Обновить» для загрузки метрик")}</div>`;
    }
    const kpi = ov.kpi || {};
    const kpiItems = [
      { label: "Оборот (GMV)", value: fmtRub(kpi.gmvRub), delta: `${kpi.requestsCount || 0} заявок`, tone: "accent", note: `Ожидают: ${kpi.pendingRequestsCount || 0}`, action: "go", actionVal: "admin-disputes" },
      { label: "Сбор сервиса (5%)", value: fmtRub(kpi.feeRub), delta: `СБП 1%: ${fmtRub(kpi.sbpFeeRub)}`, tone: "pro", note: "Комиссия маркетплейса", action: "go", actionVal: "admin-finance" },
      { label: "Выплаты (94%)", value: fmtRub(kpi.payoutRub), delta: `${kpi.payoutsCount || 0} запросов`, tone: "confirm", note: "К переводу / выплачено", action: "go", actionVal: "admin-finance" },
      { label: "Споры и возвраты", value: String(kpi.openDisputesCount || 0), delta: `Возвратов: ${kpi.pendingRefundsCount || 0}`, tone: (kpi.openDisputesCount || 0) > 0 ? "bad" : "confirm", note: "Открытые споры учеников", action: "go", actionVal: "admin-disputes" },
      { label: "Пользователи и анкеты", value: String(kpi.usersCount || 0), delta: `Новых заявок: ${kpi.newTutorApplicationsCount || 0}`, tone: "notif", note: `Анкет в каталоге: ${kpi.tutorsCount || 0}`, action: "go", actionVal: "admin-users" },
      { label: "Техподдержка", value: String(kpi.openSupportCount !== undefined ? kpi.openSupportCount : (kpi.newFeedbackCount || 0)), delta: `Outbox: ${kpi.outboxPending || 0}`, tone: "gold", note: "Обращения в разделе «Общение»", action: "go", actionVal: "admin-support" }
    ];
    const kpiHTML = (EGE.kit && typeof EGE.kit.adminKpiGridHTML === "function")
      ? EGE.kit.adminKpiGridHTML(kpiItems)
      : "";

    const channels = Array.isArray(ov.channelShare) ? ov.channelShare : [];
    const channelsHTML = channels.length
      ? `<div class="adm-section-card">
          <div class="row between"><h2 class="h3" style="margin:0">Источники анкет репетиторов</h2><span class="small muted">${kpi.tutorsCount || 0} всего</span></div>
          <div class="adm-bar-list">
            ${channels.map((ch) => `<div class="adm-bar-row">
              <div class="row between small"><b>${esc(ch.channel || "—")}</b><span class="num muted">${ch.count || 0} (${ch.sharePct || 0}%)</span></div>
              <div class="adm-bar-track"><div class="adm-bar-fill" style="width:${Math.min(100, Math.max(4, Number(ch.sharePct) || 0))}%"></div></div>
            </div>`).join("")}
          </div>
        </div>`
      : "";

    const daily = Array.isArray(ov.dailySeries) ? ov.dailySeries.slice(-14).reverse() : [];
    const dailyHTML = daily.length
      ? `<div class="adm-section-card">
          <h2 class="h3" style="margin:0">Динамика по дням</h2>
          <div class="adm-list">
            ${daily.map((d) => `<div class="adm-kv-row">
              <span class="adm-kv-key num">${esc(d.date)} · заявок ${d.requests || 0} (принято ${d.accepted || 0})</span>
              <span class="adm-kv-val num">GMV ${fmtRub(d.gmvRub)} · сбор ${fmtRub(d.feeRub)}</span>
            </div>`).join("")}
          </div>
        </div>`
      : "";

    const storage = ov.storage || {};
    const storageHTML = `<div class="adm-section-card">
      <div class="row between">
        <h2 class="h3" style="margin:0">Хранилище и синхронизация</h2>
        ${statusBadgeHTML(storage.ok ? "verified" : "flagged")}
      </div>
      <div class="adm-kv-list">
        <div class="adm-kv-row"><span class="adm-kv-key">Режим БД</span><span class="adm-kv-val">${esc(storage.mode || "postgres")}</span></div>
        <div class="adm-kv-row"><span class="adm-kv-key">PostgreSQL</span><span class="adm-kv-val">${esc(storage.postgres || "ok")}</span></div>
        <div class="adm-kv-row"><span class="adm-kv-key">Outbox в очереди</span><span class="adm-kv-val num">${Number(storage.outboxPending) || 0}</span></div>
      </div>
    </div>`;

    return `<div class="adm-wrap">${head}${kpiHTML}<div class="adm-ops-grid">${channelsHTML}${storageHTML}</div>${dailyHTML}</div>`;
  }

  function subTabsHTML(parentTab, tabs) {
    const cur = state.subTabs[parentTab] || tabs[0][0];
    return `<div class="adm-subtabs" role="group" aria-label="Подразделы">
      ${tabs.map(([id, label]) => `<button type="button" class="adm-subtab" data-a="adm-subtab" data-tab="${esc(parentTab)}" data-v="${esc(id)}" aria-pressed="${cur === id ? "true" : "false"}">${esc(label)}</button>`).join("")}
    </div>`;
  }

  function toolbarHTML(filterKey, options) {
    const cur = state.filters[filterKey] || "all";
    return `<div class="adm-toolbar">
      <input type="search" class="adm-search-inp" placeholder="Поиск по имени, ID, предмету или контакту…" value="${esc(state.filters.searchQ)}" data-adm-input="search">
      <div class="adm-filter-pills">
        ${options.map(([val, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="${esc(filterKey)}" data-v="${esc(val)}" aria-pressed="${cur === val ? "true" : "false"}">${esc(lbl)}</button>`).join("")}
      </div>
    </div>`;
  }

  function renderDisputes() {
    const sub = state.subTabs["admin-disputes"] || "disputes";
    const head = sectionHeaderHTML("Модерация сделок", "Споры и журнал уроков", "admin-disputes");
    const tabs = subTabsHTML("admin-disputes", [
      ["disputes", "Споры и возвраты"],
      ["requests", "Журнал уроков"]
    ]);

    if (sub === "requests") {
      const tb = toolbarHTML("requestStatus", [["all", "Все"], ["pending", "Ожидают"], ["accepted", "Приняты"], ["declined", "Отклонены"], ["refunded", "Возврат"]]);
      const raw = state.data.requests && state.data.requests.requests ? state.data.requests.requests : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("requests", "Нет данных")}</div>`;
      const items = raw.filter((r) => {
        if (state.filters.requestStatus !== "all" && String(r.status || "").toLowerCase() !== state.filters.requestStatus) return false;
        return matchesSearch([r.id, r.tutorName, r.tutorId, r.studentName, r.subjectName, r.subject, r.slotDate, r.dayIso, r.hourSlot, r.hour]);
      });
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((r) => {
            const curSel = state.drafts.requestStatus[r.id] || r.status || "pending";
            return `<div class="adm-item-card">
              <div class="adm-item-top">
                <div class="adm-item-title">
                  <b>${esc(r.studentName || "Ученик")} → ${esc(r.tutorName || r.tutorId)}</b>
                  ${statusBadgeHTML(r.status)}
                  <span class="chip num">эскроу: ${esc(r.escrowStatus || "none")}</span>
                </div>
                <b class="num">${fmtRub(r.finalPriceRub || r.counterPriceRub || r.offerPriceRub || r.finalPrice || r.counterPrice || r.offerPrice || 0)}</b>
              </div>
              <div class="adm-item-meta">
                <span>ID: <code>${esc(r.id)}</code></span>
                <span>${esc(r.subjectName || r.subject || "Предмет")}</span>
                <span class="num">${esc(r.slotDate || r.dayIso || "")} ${esc(r.hourSlot || r.hour || "")}</span>
              </div>
              <div class="adm-item-actions">
                <select class="adm-inline-select" data-adm-change="req-status" data-id="${esc(r.id)}">
                  ${["pending", "accepted", "declined", "refunded"].map((st) => `<option value="${st}"${curSel === st ? " selected" : ""}>${st}</option>`).join("")}
                </select>
                <button type="button" class="btn sm" data-a="adm-req-apply" data-id="${esc(r.id)}">Применить</button>
              </div>
            </div>`;
          }).join("")}</div>`
        : `<div class="adm-empty"><b>Заявок по фильтру не найдено</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    const tb = toolbarHTML("disputeStatus", [["all", "Все"], ["open", "Открытые"], ["refunded", "Возврат"], ["rejected", "Отклонённые"]]);
    const raw = state.data.disputes && state.data.disputes.disputes ? state.data.disputes.disputes : null;
    if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("disputes", "Нет данных")}</div>`;
    const items = raw.filter((d) => {
      if (state.filters.disputeStatus !== "all" && String(d.status || "").toLowerCase() !== state.filters.disputeStatus) return false;
      return matchesSearch([d.id, d.bookingId, d.tutorName, d.tutorId, d.studentName, d.reason, d.comment]);
    });
    const listHTML = items.length
      ? `<div class="adm-list">${items.map((d) => `<div class="adm-item-card">
          <div class="adm-item-top">
            <div class="adm-item-title">
              <b>${esc(d.studentName || "Ученик")} · ${esc(d.tutorName || d.tutorId)}</b>
              ${statusBadgeHTML(d.status)}
            </div>
            <b class="num">${fmtRub(d.amountRub || 0)}</b>
          </div>
          <div class="adm-item-meta">
            <span>Спор <code>${esc(d.id)}</code></span>
            <span>Заявка <code>${esc(d.bookingId)}</code></span>
            <span class="num">${fmtDate(d.createdAt)}</span>
          </div>
          ${d.reason ? `<p class="small" style="margin:0">${esc(d.reason)}</p>` : ""}
          ${(d.comment && d.comment !== d.reason) ? `<p class="small" style="margin:0">${esc(d.comment)}</p>` : ""}
          ${d.resolutionNote ? `<div class="small muted">Решение: ${esc(d.resolutionNote)}</div>` : ""}
          ${String(d.status || "").toLowerCase() === "open"
            ? `<div class="adm-item-actions">
                <button type="button" class="btn confirm sm" data-a="adm-dispute-modal" data-id="${esc(d.id)}" data-v="refund">Одобрить возврат 100%</button>
                <button type="button" class="btn ghost sm" data-a="adm-dispute-modal" data-id="${esc(d.id)}" data-v="reject">Отклонить спор</button>
              </div>`
            : ""}
        </div>`).join("")}</div>`
      : `<div class="adm-empty"><b>Споров по фильтру нет</b></div>`;
    return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
  }

  function renderTutors() {
    const sub = state.subTabs["admin-tutors"] || "catalog";
    const head = sectionHeaderHTML("Преподаватели и проверка", "Репетиторы, дипломы и заявки", "admin-tutors");
    const tabs = subTabsHTML("admin-tutors", [
      ["catalog", "Каталог и модерация"],
      ["verifications", "Проверка дипломов"],
      ["applications", "Заявки с лендинга"]
    ]);

    if (sub === "verifications") {
      const tb = toolbarHTML("verStatus", [["pending", "На проверке"], ["approved", "Одобрены"], ["rejected", "Отклонены"], ["all", "Все"]]);
      const raw = state.data.verifications && state.data.verifications.verifications ? state.data.verifications.verifications : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("verifications", "Нет данных")}</div>`;
      const items = raw.filter((v) => matchesSearch([v.id, v.tutorName, v.tutorId, v.docType, v.title, v.originalFilename]));
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((v) => {
            const fileUrl = v.fileUrl || (apiAdmin() ? apiAdmin().verificationFileUrl(v.id) : "");
            const isImg = String(v.contentType || "").startsWith("image/");
            return `<div class="adm-item-card">
              <div class="adm-item-top">
                <div class="adm-item-title">
                  <b>${esc(v.tutorName || v.tutorId || "Преподаватель")}</b>
                  ${statusBadgeHTML(v.status)}
                  <span class="chip">${esc(v.docType || "diploma")}</span>
                </div>
                <span class="small muted num">${fmtDate(v.createdAt)}</span>
              </div>
              <div class="adm-item-meta">
                <span>Файл: <b>${esc(v.originalFilename || v.title || v.id)}</b></span>
                ${v.comment ? `<span>Комментарий: ${esc(v.comment)}</span>` : ""}
              </div>
              ${v.reviewNote ? `<div class="small muted">Заметка модератора: ${esc(v.reviewNote)}</div>` : ""}
              <div class="adm-item-actions">
                ${fileUrl ? `<button type="button" class="btn ghost sm" data-a="adm-preview-file" data-url="${esc(fileUrl)}" data-title="${esc(v.originalFilename || v.title || "Документ")}" data-kind="${isImg ? "img" : "pdf"}">${icon("eye")}<span>Открыть скан</span></button>` : ""}
                ${String(v.status || "").toLowerCase() === "pending"
                  ? `<button type="button" class="btn confirm sm" data-a="adm-ver-modal" data-id="${esc(v.id)}" data-v="approve">Одобрить (синяя галочка)</button>
                     <button type="button" class="btn ghost sm" data-a="adm-ver-modal" data-id="${esc(v.id)}" data-v="reject">Отклонить</button>`
                  : ""}
              </div>
            </div>`;
          }).join("")}</div>`
        : `<div class="adm-empty"><b>Заявок на проверку документов нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    if (sub === "applications") {
      const tb = toolbarHTML("appStatus", [["all", "Все"], ["new", "Новые"], ["approved", "Одобрены"], ["rejected", "Отклонены"]]);
      const raw = state.data.applications && state.data.applications.applications ? state.data.applications.applications : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("applications", "Нет данных")}</div>`;
      const items = raw.filter((ap) => {
        if (state.filters.appStatus !== "all" && String(ap.status || "").toLowerCase() !== state.filters.appStatus) return false;
        return matchesSearch([ap.id, ap.name, ap.subjectName, ap.contact, ap.source]);
      });
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((ap) => `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(ap.name)}</b>
                ${statusBadgeHTML(ap.status)}
                <span class="chip">${esc(ap.subjectName || ap.subject)}</span>
              </div>
              <b class="num">${fmtRub(ap.rate)}/ч</b>
            </div>
            <div class="adm-item-meta">
              <span>Контакт: <b>${esc(ap.contact)}</b></span>
              <span>Источник: ${esc(ap.source || "landing")}</span>
              <span class="num">${fmtDate(ap.createdAt)}</span>
            </div>
            ${ap.reviewNote ? `<div class="small muted">Заметка: ${esc(ap.reviewNote)}</div>` : ""}
            ${String(ap.status || "").toLowerCase() === "new"
              ? `<div class="adm-item-actions">
                  <button type="button" class="btn confirm sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="approve_publish">Одобрить и в каталог</button>
                  <button type="button" class="btn sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="approved">Одобрить</button>
                  <button type="button" class="btn ghost sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="rejected">Отклонить</button>
                </div>`
              : ""}
          </div>`).join("")}</div>`
        : `<div class="adm-empty"><b>Заявок с лендинга по фильтру нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    const tb = `<div class="adm-toolbar">
      <input type="search" class="adm-search-inp" placeholder="Поиск репетитора по имени, предмету, городу…" value="${esc(state.filters.searchQ)}" data-adm-input="search">
    </div>`;
    const raw = state.data.tutors && state.data.tutors.tutors ? state.data.tutors.tutors : null;
    if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("tutors", "Нет данных")}</div>`;
    const items = raw.filter((t) => matchesSearch([t.id, t.name, t.subjectName, t.city, t.sourceChannel, t.tariffId]));
    const listHTML = items.length
      ? `<div class="adm-list">${items.map((t) => {
          const curTariff = state.drafts.tutorTariff[t.id] || t.tariffId || "free";
          return `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(t.name)}</b>
                ${t.verified ? modBadge("verified", "Проверен ✓") : modBadge("pending", "Не проверен")}
                ${t.bumpedToday ? `<span class="chip accent">В топе</span>` : ""}
                <span class="chip">${esc(t.subjectName || t.subject || "Предмет")}</span>
              </div>
              <b class="num">${fmtRub(t.baseRate || t.rate || 0)}/ч</b>
            </div>
            <div class="adm-item-meta">
              <span>ID: <code>${esc(t.id)}</code></span>
              <span>Канал: ${esc(t.sourceChannel || "—")}</span>
              <span>Рейтинг: <b class="num">${esc(t.rating || "5.0")}</b></span>
            </div>
            <div class="adm-item-actions">
              <button type="button" class="btn ${t.verified ? "ghost" : "confirm"} sm" data-a="adm-tutor-mod" data-id="${esc(t.id)}" data-field="verified" data-v="${t.verified ? "0" : "1"}">${t.verified ? "Снять галочку" : "Верифицировать"}</button>
              <button type="button" class="btn ghost sm" data-a="adm-tutor-mod" data-id="${esc(t.id)}" data-field="bumped" data-v="${t.bumpedToday ? "0" : "1"}">${t.bumpedToday ? "Убрать из топа" : "Поднять в топ"}</button>
              <select class="adm-inline-select" data-adm-change="tutor-tariff" data-id="${esc(t.id)}">
                ${["free", "trial5k", "month10k"].map((tf) => `<option value="${tf}"${curTariff === tf ? " selected" : ""}>Тариф: ${tf}</option>`).join("")}
              </select>
              <button type="button" class="btn sm" data-a="adm-tutor-tariff" data-id="${esc(t.id)}">Сохранить тариф</button>
            </div>
          </div>`;
        }).join("")}</div>`
      : `<div class="adm-empty"><b>Репетиторы не найдены</b></div>`;
    return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
  }

  function renderFinance() {
    const sub = state.subTabs["admin-finance"] || "payouts";
    const head = sectionHeaderHTML("Финансы и ФНС", "Выплаты НПД, пополнения и возвраты", "admin-finance");
    const tabs = subTabsHTML("admin-finance", [
      ["payouts", "Выплаты НПД"],
      ["payments", "Пополнения"],
      ["refunds", "Возвраты"],
      ["npd", "Чеки НПД"]
    ]);

    if (sub === "payments") {
      const tb = toolbarHTML("paymentStatus", [["all", "Все"], ["pending", "Ожидают"], ["succeeded", "Оплачены"], ["canceled", "Отменены"]]);
      const gw = state.data.payments && state.data.payments.paymentsGateway ? state.data.payments.paymentsGateway : null;
      const gwBannerHTML = gw
        ? `<div class="adm-section-card" style="padding:12px 14px">
            <div class="row" style="justify-content:space-between;gap:10px;flex-wrap:wrap">
              <div class="row" style="gap:8px">
                <b>Платёжный шлюз:</b>
                ${gw.configured
                  ? `<span class="adm-status is-ok">${esc(gw.provider.toUpperCase())} подключён ✓</span>`
                  : `<span class="adm-status is-warn">Онлайн-эквайринг не подключён</span>`}
              </div>
              <span class="small muted">${gw.configured
                ? "Пополнения и подписки проходят через реальный эквайринг (СБП / карты РФ)."
                : "Фейковые оплаты и бесплатные пополнения отключены. Пополнение баланса возможно вручную во вкладке «Пользователи» либо после добавления ключей Т-Касса / ЮKassa / Pally."}</span>
            </div>
          </div>`
        : "";
      const raw = state.data.payments && state.data.payments.payments ? state.data.payments.payments : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("payments", "Нет данных")}</div>`;
      const items = raw.filter((p) => matchesSearch([p.id, p.provider, p.providerPaymentId, p.userId, p.description, p.status]));
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((p) => `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>Пополнение <code>${esc(p.id)}</code></b>
                ${statusBadgeHTML(p.status)}
                <span class="chip">${esc(p.provider || "none")}</span>
              </div>
              <b class="num">${fmtRub(p.amountRub || p.amount || 0)}</b>
            </div>
            <div class="adm-item-meta">
              <span>User #${esc(p.userId || "—")}</span>
              ${p.providerPaymentId ? `<span>Внешний ID: <code>${esc(p.providerPaymentId)}</code></span>` : ""}
              <span class="num">${fmtDate(p.createdAt)}</span>
            </div>
            <div class="adm-item-actions">
              <button type="button" class="btn ghost sm" data-a="adm-pay-sync" data-id="${esc(p.id)}">Сверить статус</button>
              ${String(p.status || "").toLowerCase() === "succeeded"
                ? `<button type="button" class="btn sm" data-a="adm-pay-refund-modal" data-id="${esc(p.id)}" data-amount="${esc(p.amountRub || p.amount || 0)}">Оформить возврат</button>`
                : ""}
            </div>
          </div>`).join("")}</div>`
        : `<div class="adm-empty"><b>Пополнений по фильтру нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${gwBannerHTML}${tb}${listHTML}</div>`;
    }

    if (sub === "refunds") {
      const tb = toolbarHTML("refundStatus", [["all", "Все"], ["requested", "Запросы"], ["pending", "В работе"], ["succeeded", "Возвращено"], ["rejected", "Отклонено"]]);
      const raw = state.data.refunds && state.data.refunds.refunds ? state.data.refunds.refunds : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("refunds", "Нет данных")}</div>`;
      const items = raw.filter((r) => matchesSearch([r.id, r.paymentIntentId, r.userId, r.reason, r.status]));
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((r) => {
            const st = String(r.status || "").toLowerCase();
            return `<div class="adm-item-card">
              <div class="adm-item-top">
                <div class="adm-item-title">
                  <b>Возврат <code>${esc(r.id)}</code></b>
                  ${statusBadgeHTML(r.status)}
                </div>
                <b class="num">${fmtRub(r.amountRub || 0)}</b>
              </div>
              <div class="adm-item-meta">
                <span>Intent: <code>${esc(r.paymentIntentId || "—")}</code></span>
                <span>User #${esc(r.userId || "—")}</span>
                <span class="num">${fmtDate(r.createdAt)}</span>
              </div>
              ${r.reason ? `<p class="small" style="margin:0">${esc(r.reason)}</p>` : ""}
              ${r.reviewNote ? `<div class="small muted">Заметка: ${esc(r.reviewNote)}</div>` : ""}
              <div class="adm-item-actions">
                ${["requested", "failed"].includes(st) ? `<button type="button" class="btn confirm sm" data-a="adm-ref-dispatch" data-id="${esc(r.id)}">Отправить возврат</button>` : ""}
                ${["pending", "requested"].includes(st) ? `<button type="button" class="btn ghost sm" data-a="adm-ref-sync" data-id="${esc(r.id)}">Сверить</button>` : ""}
                ${["requested", "pending"].includes(st) ? `<button type="button" class="btn ghost sm" data-a="adm-ref-reject-modal" data-id="${esc(r.id)}">Отклонить</button>` : ""}
              </div>
            </div>`;
          }).join("")}</div>`
        : `<div class="adm-empty"><b>Возвратов по фильтру нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    if (sub === "npd") {
      const tb = `<div class="adm-toolbar"><input type="search" class="adm-search-inp" placeholder="Поиск по репетитору, ИНН или ID чека…" value="${esc(state.filters.searchQ)}" data-adm-input="search"></div>`;
      const raw = state.data.npdReceipts && state.data.npdReceipts.receipts ? state.data.npdReceipts.receipts : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("npdReceipts", "Нет данных")}</div>`;
      const items = raw.filter((r) => matchesSearch([r.payoutId, r.tutorId, r.tutorName, r.tutorInn, r.receiptUuid, r.npdReceipt]));
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((r) => {
            const rcStatus = r.status || r.npdStatus || "none";
            const rcUuid = r.receiptUuid || r.npdReceipt || "";
            const rcUrl = r.receiptUrl || r.npdReceiptUrl || "";
            return `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(r.tutorName || r.tutorId)}</b>
                ${statusBadgeHTML(rcStatus)}
              </div>
              <b class="num">${fmtRub(r.amountRub || 0)}</b>
            </div>
            <div class="adm-item-meta">
              <span>Выплата <code>${esc(r.payoutId || r.id || "—")}</code></span>
              ${r.tutorInn ? `<span class="num">ИНН ${esc(r.tutorInn)}</span>` : ""}
              ${rcUuid ? `<span>Чек: <code>${esc(rcUuid)}</code></span>` : ""}
              ${r.createdAt ? `<span class="num">${fmtDate(r.createdAt)}</span>` : ""}
            </div>
            ${r.errorMessage ? `<div class="notice">${esc(r.errorMessage)}</div>` : ""}
            ${rcUrl ? `<div class="adm-item-actions"><a class="btn ghost sm" href="${esc(rcUrl)}" target="_blank" rel="noopener">Открыть чек ФНС</a></div>` : ""}
          </div>`;
          }).join("")}</div>`
        : `<div class="adm-empty"><b>Чеков НПД пока нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    const tb = toolbarHTML("payoutStatus", [["all", "Все"], ["processing", "В работе"], ["succeeded", "Выплачены"], ["rejected", "Отклонены"]]);
    const raw = state.data.payouts && state.data.payouts.payouts ? state.data.payouts.payouts : null;
    if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("payouts", "Нет данных")}</div>`;
    const items = raw.filter((p) => {
      if (state.filters.payoutStatus !== "all" && String(p.status || "").toLowerCase() !== state.filters.payoutStatus) return false;
      return matchesSearch([p.id, p.tutorName, p.tutorId, p.destinationMasked, p.bank, p.tutorInn]);
    });
    const listHTML = items.length
      ? `<div class="adm-list">${items.map((p) => {
          const curSel = state.drafts.payoutStatus[p.id] || p.status || "processing";
          return `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(p.tutorName || p.tutorId)}</b>
                ${statusBadgeHTML(p.status)}
                <span class="chip">${esc(p.method || "sbp")}</span>
                ${p.npdStatus && p.npdStatus !== "none" ? statusBadgeHTML(p.npdStatus) : ""}
              </div>
              <b class="num">${fmtRub(p.amountRub || 0)}</b>
            </div>
            <div class="adm-item-meta">
              <span>ID: <code>${esc(p.id)}</code></span>
              <span>${esc(p.destinationMasked || p.bank || "—")}</span>
              <span>Провайдер: ${esc(p.provider || "manual")}</span>
              <span class="num">${fmtDate(p.createdAt)}</span>
            </div>
            ${p.errorMessage ? `<div class="notice">${esc(p.errorMessage)}</div>` : ""}
            <div class="adm-item-actions">
              <button type="button" class="btn confirm sm" data-a="adm-payout-dispatch-modal" data-id="${esc(p.id)}">Отправить выплату</button>
              <button type="button" class="btn ghost sm" data-a="adm-payout-sync" data-id="${esc(p.id)}">Сверить</button>
              <button type="button" class="btn ghost sm" data-a="adm-payout-npd-modal" data-id="${esc(p.id)}">Чек НПД</button>
              ${p.npdReceipt ? `<button type="button" class="btn ghost sm" data-a="adm-payout-npd-cancel" data-id="${esc(p.id)}">Аннулировать чек</button>` : ""}
              <select class="adm-inline-select" data-adm-change="payout-status" data-id="${esc(p.id)}">
                ${["processing", "succeeded", "rejected"].map((st) => `<option value="${st}"${curSel === st ? " selected" : ""}>${st}</option>`).join("")}
              </select>
              <button type="button" class="btn sm" data-a="adm-payout-status-apply" data-id="${esc(p.id)}">Статус</button>
            </div>
          </div>`;
        }).join("")}</div>`
      : `<div class="adm-empty"><b>Выплат по фильтру нет</b></div>`;
    return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
  }

  function renderFeedback() {
    const head = sectionHeaderHTML("Тикеты пользователей", "Обратная связь и баг-репорты", "admin-feedback");
    const tb = `<div class="adm-toolbar">
      <input type="search" class="adm-search-inp" placeholder="Поиск по теме, тексту или контакту…" value="${esc(state.filters.searchQ)}" data-adm-input="search">
      <div class="adm-filter-pills">
        ${[["all", "Все типы"], ["bug", "Баги"], ["cooperation", "Сотрудничество"]].map(([v, l]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="fbKind" data-v="${v}" aria-pressed="${state.filters.fbKind === v ? "true" : "false"}">${l}</button>`).join("")}
        ${[["all", "Все статусы"], ["new", "Новые"], ["in_progress", "В работе"], ["resolved", "Решены"], ["closed", "Закрыты"]].map(([v, l]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="fbStatus" data-v="${v}" aria-pressed="${state.filters.fbStatus === v ? "true" : "false"}">${l}</button>`).join("")}
      </div>
    </div>`;
    const raw = state.data.feedback && state.data.feedback.tickets ? state.data.feedback.tickets : null;
    if (!raw) return `<div class="adm-wrap">${head}${tb}${renderLoadingOrError("feedback", "Нет данных")}</div>`;
    const items = raw.filter((t) => matchesSearch([t.id, t.subject, t.message, t.contact, t.authorName]));
    const listHTML = items.length
      ? `<div class="adm-list">${items.map((t) => {
          const atts = Array.isArray(t.attachments) ? t.attachments : [];
          return `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(t.subject || (t.kind === "cooperation" ? "Сотрудничество" : "Баг-репорт"))}</b>
                ${statusBadgeHTML(t.status)}
                <span class="chip">${t.kind === "cooperation" ? "Сотрудничество" : "Баг"}</span>
              </div>
              <span class="small muted num">${fmtDate(t.createdAt)}</span>
            </div>
            <div class="adm-item-meta">
              <span>Автор: <b>${esc(t.authorName || "Гость")}</b></span>
              ${t.contact ? `<span>Контакт: <b>${esc(t.contact)}</b></span>` : ""}
              <span>ID: <code>${esc(t.id)}</code></span>
            </div>
            ${t.message ? `<p class="small" style="margin:0;white-space:pre-wrap">${esc(t.message)}</p>` : ""}
            ${atts.length
              ? `<div class="adm-att-list">${atts.map((att) => {
                  const url = apiAdmin() ? apiAdmin().feedbackFileUrl(t.id, att.assetId) : "";
                  const isImg = String(att.contentType || "").startsWith("image/");
                  return `<button type="button" class="adm-att-chip" data-a="adm-preview-file" data-url="${esc(url)}" data-title="${esc(att.filename || "Вложение")}" data-kind="${isImg ? "img" : "pdf"}">${icon("file")}<span>${esc(att.filename || att.assetId)}</span></button>`;
                }).join("")}</div>`
              : ""}
            ${t.reviewNote ? `<div class="small muted">Заметка: ${esc(t.reviewNote)}</div>` : ""}
            <div class="adm-item-actions">
              <button type="button" class="btn ghost sm" data-a="adm-fb-modal" data-id="${esc(t.id)}" data-v="in_progress">В работу</button>
              <button type="button" class="btn confirm sm" data-a="adm-fb-modal" data-id="${esc(t.id)}" data-v="resolved">Решено</button>
              <button type="button" class="btn ghost sm" data-a="adm-fb-modal" data-id="${esc(t.id)}" data-v="closed">Закрыть</button>
            </div>
          </div>`;
        }).join("")}</div>`
      : `<div class="adm-empty"><b>Обращений по фильтру нет</b></div>`;
    return `<div class="adm-wrap">${head}${tb}${listHTML}</div>`;
  }

  function renderUsers() {
    const sub = state.subTabs["admin-users"] || "users";
    const head = sectionHeaderHTML("Администрирование", "Пользователи", "admin-users");
    const tabs = subTabsHTML("admin-users", [
      ["users", "Пользователи"],
      ["verifications", "Проверка дипломов"],
      ["applications", "Заявки с лендинга"],
      ["whitelist", "Белый список"],
      ["blacklist", "Чёрный список"]
    ]);

    if (sub === "verifications") {
      const tb = toolbarHTML("verStatus", [["pending", "На проверке"], ["approved", "Одобрены"], ["rejected", "Отклонены"], ["all", "Все"]]);
      const raw = state.data.verifications && state.data.verifications.verifications ? state.data.verifications.verifications : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("verifications", "Нет данных")}</div>`;
      const items = raw.filter((v) => matchesSearch([v.id, v.tutorName, v.tutorId, v.docType, v.title, v.originalFilename]));
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((v) => {
            const fileUrl = v.fileUrl || (apiAdmin() ? apiAdmin().verificationFileUrl(v.id) : "");
            const isImg = String(v.contentType || "").startsWith("image/");
            return `<div class="adm-item-card">
              <div class="adm-item-top">
                <div class="adm-item-title">
                  <b>${esc(v.tutorName || v.tutorId || "Преподаватель")}</b>
                  ${statusBadgeHTML(v.status)}
                  <span class="chip">${esc(v.docType || "diploma")}</span>
                </div>
                <span class="small muted num">${fmtDate(v.createdAt)}</span>
              </div>
              <div class="adm-item-meta">
                <span>Файл: <b>${esc(v.originalFilename || v.title || v.id)}</b></span>
                ${v.comment ? `<span>Комментарий: ${esc(v.comment)}</span>` : ""}
              </div>
              ${v.reviewNote ? `<div class="small muted">Заметка модератора: ${esc(v.reviewNote)}</div>` : ""}
              <div class="adm-item-actions">
                ${fileUrl ? `<button type="button" class="btn ghost sm" data-a="adm-preview-file" data-url="${esc(fileUrl)}" data-title="${esc(v.originalFilename || v.title || "Документ")}" data-kind="${isImg ? "img" : "pdf"}">${icon("eye")}<span>Открыть скан</span></button>` : ""}
                ${String(v.status || "").toLowerCase() === "pending"
                  ? `<button type="button" class="btn confirm sm" data-a="adm-ver-modal" data-id="${esc(v.id)}" data-v="approve">Одобрить (синяя галочка)</button>
                     <button type="button" class="btn ghost sm" data-a="adm-ver-modal" data-id="${esc(v.id)}" data-v="reject">Отклонить</button>`
                  : ""}
              </div>
            </div>`;
          }).join("")}</div>`
        : `<div class="adm-empty"><b>Заявок на проверку документов нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    if (sub === "applications") {
      const tb = toolbarHTML("appStatus", [["all", "Все"], ["new", "Новые"], ["approved", "Одобрены"], ["rejected", "Отклонены"]]);
      const raw = state.data.applications && state.data.applications.applications ? state.data.applications.applications : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${tb}${renderLoadingOrError("applications", "Нет данных")}</div>`;
      const items = raw.filter((ap) => {
        if (state.filters.appStatus !== "all" && String(ap.status || "").toLowerCase() !== state.filters.appStatus) return false;
        return matchesSearch([ap.id, ap.name, ap.subjectName, ap.contact, ap.source]);
      });
      const listHTML = items.length
        ? `<div class="adm-list">${items.map((ap) => `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(ap.name)}</b>
                ${statusBadgeHTML(ap.status)}
                <span class="chip">${esc(ap.subjectName || ap.subject)}</span>
              </div>
              <b class="num">${fmtRub(ap.rate)}/ч</b>
            </div>
            <div class="adm-item-meta">
              <span>Контакт: <b>${esc(ap.contact)}</b></span>
              <span>Источник: ${esc(ap.source || "landing")}</span>
              <span class="num">${fmtDate(ap.createdAt)}</span>
            </div>
            ${ap.reviewNote ? `<div class="small muted">Заметка: ${esc(ap.reviewNote)}</div>` : ""}
            ${String(ap.status || "").toLowerCase() === "new"
              ? `<div class="adm-item-actions">
                  <button type="button" class="btn confirm sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="approve_publish">Одобрить и в каталог</button>
                  <button type="button" class="btn sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="approved">Одобрить</button>
                  <button type="button" class="btn ghost sm" data-a="adm-app-modal" data-id="${esc(ap.id)}" data-v="rejected">Отклонить</button>
                </div>`
              : ""}
          </div>`).join("")}</div>`
        : `<div class="adm-empty"><b>Заявок с лендинга по фильтру нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${tb}${listHTML}</div>`;
    }

    if (sub === "whitelist") {
      const wl = state.data.whitelist;
      if (!wl) return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("whitelist", "Нет данных")}</div>`;
      const items = Array.isArray(wl.items) ? wl.items : [];
      const envPhones = Array.isArray(wl.envPhones) ? wl.envPhones : [];
      const addFormHTML = `<form class="adm-section-card" data-f="adm-whitelist-add">
        <div class="stack" style="gap:3px">
          <h2 class="h3" style="margin:0">Добавить номер в белый список</h2>
          <span class="small muted">Только номера из этого списка (и ENV) могут входить на /admin</span>
        </div>
        <div class="adm-inline-form is-3col">
          ${adminPhoneInputHTML("adm-wl-phone", "adm-wl-phone-inp", "Номер телефона для белого списка")}
          <input type="text" name="label" class="adm-search-inp" data-adm-input="wl-label" value="${esc(state.drafts.wlLabel || "")}" placeholder="Метка (например: Владелец)">
          <button type="submit" class="btn sm adm-form-submit-btn">${icon("plus")}<span>Добавить</span></button>
        </div>
      </form>`;
      const dbTableHTML = items.length
        ? `<div class="adm-table-card">
            <div class="bb-table-scroll">
              <table class="bb-data-table adm-users-table" aria-label="Белый список администраторов">
                <thead>
                  <tr>
                    <th>Номер телефона</th>
                    <th>Метка</th>
                    <th>Добавил</th>
                    <th>Дата</th>
                    <th class="adm-col-actions">Действия</th>
                  </tr>
                </thead>
                <tbody>
                  ${items.map((it) => `<tr>
                    <td class="adm-cell-primary" data-label="Номер телефона"><b class="num">${esc(it.phone || ("+" + it.phoneDigits))}</b></td>
                    <td data-label="Метка">${it.label ? `<span class="chip">${esc(it.label)}</span>` : `<span class="small muted">—</span>`}</td>
                    <td class="small muted" data-label="Добавил">${esc(it.addedBy || "system")}</td>
                    <td class="num small muted" data-label="Дата">${fmtDate(it.createdAt)}</td>
                    <td class="adm-col-actions" data-label="Действия">
                      <div class="adm-tbl-actions">
                        <button type="button" class="adm-tbl-btn is-danger-quiet" data-a="adm-whitelist-remove" data-id="${esc(it.phoneDigits)}">${icon("trash")}<span>Удалить</span></button>
                      </div>
                    </td>
                  </tr>`).join("")}
                </tbody>
              </table>
            </div>
          </div>`
        : `<div class="adm-empty"><b>В БД пока нет номеров белого списка</b></div>`;
      const envHTML = envPhones.length
        ? `<div class="adm-section-card">
            <h2 class="h3" style="margin:0">Номера из переменной окружения ADMIN_ALLOWED_PHONES</h2>
            <div class="adm-filter-pills">${envPhones.map((d) => `<span class="chip accent num">+${esc(d)}</span>`).join("")}</div>
          </div>`
        : "";
      return `<div class="adm-wrap">${head}${tabs}${addFormHTML}${dbTableHTML}${envHTML}</div>`;
    }

    if (sub === "blacklist") {
      const bl = state.data.blacklist;
      if (!bl) return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("blacklist", "Нет данных")}</div>`;
      const items = Array.isArray(bl.items) ? bl.items : [];
      const addFormHTML = `<form class="adm-section-card" data-f="adm-blacklist-add">
        <div class="stack" style="gap:3px">
          <h2 class="h3" style="margin:0">Добавить в чёрный список</h2>
          <span class="small muted">Заблокированные пользователи и номера не смогут войти на платформу, их текущие сессии завершатся</span>
        </div>
        <div class="adm-inline-form is-3col">
          ${adminPhoneInputHTML("adm-bl-phone", "adm-bl-phone-inp", "Номер телефона для чёрного списка")}
          <input type="text" name="reason" class="adm-search-inp" data-adm-input="bl-reason" value="${esc(state.drafts.blReason || "")}" placeholder="Причина блокировки (опционально)">
          <button type="submit" class="btn sm adm-form-submit-btn">${icon("shield")}<span>Добавить в ЧС</span></button>
        </div>
      </form>`;
      const filteredBl = items.filter((it) => matchesSearch([it.phone, it.phoneDigits, it.displayName, it.username, it.reason, it.addedBy]));
      const searchBarHTML = items.length
        ? `<div class="adm-toolbar"><input type="search" class="adm-search-inp" placeholder="Поиск по номеру, имени или причине…" value="${esc(state.filters.searchQ)}" data-adm-input="search"><span class="adm-count-pill small muted num">Записей: ${filteredBl.length}</span></div>`
        : "";
      const blTableHTML = filteredBl.length
        ? `<div class="adm-table-card">
            <div class="bb-table-scroll">
              <table class="bb-data-table adm-users-table" aria-label="Чёрный список">
                <thead>
                  <tr>
                    <th>Телефон / Пользователь</th>
                    <th>Причина</th>
                    <th>Добавил</th>
                    <th>Дата</th>
                    <th class="adm-col-actions">Действия</th>
                  </tr>
                </thead>
                <tbody>
                  ${filteredBl.map((it) => `<tr>
                    <td class="adm-cell-primary" data-label="Телефон / Пользователь">
                      <div class="adm-user-contact-cell">
                        ${it.phone ? `<b class="num">${esc(it.phone)}</b>` : ""}
                        ${(it.displayName || it.userId) ? `<span class="small muted">${esc(it.displayName || ("ID #" + it.userId))}${it.username ? ` (<code>${esc(it.username)}</code>)` : ""}</span>` : ""}
                      </div>
                    </td>
                    <td data-label="Причина">${it.reason ? esc(it.reason) : `<span class="small muted">Не указана</span>`}</td>
                    <td class="small muted" data-label="Добавил">${esc(it.addedBy || "admin")}</td>
                    <td class="num small muted" data-label="Дата">${fmtDate(it.createdAt)}</td>
                    <td class="adm-col-actions" data-label="Действия">
                      <div class="adm-tbl-actions">
                        <button type="button" class="adm-tbl-btn is-ghost-quiet" data-a="adm-blacklist-remove" data-id="${esc(it.id)}">Разблокировать</button>
                      </div>
                    </td>
                  </tr>`).join("")}
                </tbody>
              </table>
            </div>
          </div>`
        : `<div class="adm-empty"><b>Чёрный список пуст</b><span>Добавьте номер выше или заблокируйте пользователя прямо из таблицы пользователей.</span></div>`;
      return `<div class="adm-wrap">${head}${tabs}${addFormHTML}${searchBarHTML}${blTableHTML}</div>`;
    }

    const roleFilter = state.filters.userRole || "all";
    const planFilter = state.filters.userPlan || "all";
    const linkFilter = state.filters.userLink || "all";
    const activeFiltersCount = (roleFilter !== "all" ? 1 : 0) + (planFilter !== "all" ? 1 : 0) + (linkFilter !== "all" ? 1 : 0);

    const phoneSubData = state.data.phoneSubscriptions && Array.isArray(state.data.phoneSubscriptions.items)
      ? state.data.phoneSubscriptions.items
      : [];
    const pendingPhoneSubs = phoneSubData.filter((it) => it && it.status === "pending");
    const draftPlan = state.drafts.phoneSubPlan || "pro";
    const collapsed = !!state.phoneSubCollapsed;
    const phoneSubCardHTML = `<form class="adm-section-card adm-phone-sub-card${collapsed ? " is-collapsed" : ""}" data-f="adm-phone-sub-add">
      <div class="adm-card-toggle-head">
        <h2 class="h3" style="margin:0">Выдать подписку по номеру телефона (на 1 месяц)</h2>
        <button type="button" class="adm-collapse-btn" data-a="adm-phone-sub-toggle" aria-expanded="${collapsed ? "false" : "true"}" aria-label="${collapsed ? "Развернуть форму предвыдачи подписки" : "Свернуть форму предвыдачи подписки"}">
          <span>${collapsed ? "Открыть" : "Свернуть"}</span>
          <svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 4.5 6 8l3.5-3.5"/></svg>
        </button>
      </div>
      <div class="adm-phone-sub-body">
        <span class="small muted">Если пользователь ещё не зарегистрирован — тариф активируется автоматически на 30 дней сразу после регистрации по этому номеру. Если аккаунт уже есть — подписка применится сразу.</span>
        <div class="adm-inline-form adm-phone-sub-form">
          ${adminPhoneInputHTML("adm-phone-sub", "adm-phone-sub-inp", "Номер телефона для подписки")}
          <select name="planId" class="adm-inline-select" data-adm-change="phone-sub-plan" aria-label="Уровень подписки">
            <option value="start"${draftPlan === "start" ? " selected" : ""}>Старт · 490 ₽ / 1 мес</option>
            <option value="pro"${draftPlan === "pro" ? " selected" : ""}>Про · 1 990 ₽ / 1 мес</option>
            <option value="ultra"${draftPlan === "ultra" ? " selected" : ""}>Максимум · 9 900 ₽ / 1 мес</option>
          </select>
          <input type="text" name="note" class="adm-search-inp" data-adm-input="phone-sub-note" value="${esc(state.drafts.phoneSubNote || "")}" placeholder="Комментарий / имя (опционально)" aria-label="Комментарий к предвыданной подписке">
          <button type="submit" class="btn sm adm-form-submit-btn">+ Выдать на 1 мес</button>
        </div>
      </div>
    </form>`;

    const phoneSubListHTML = phoneSubData.length
      ? `<div class="adm-table-card adm-sub-table-card">
          <div class="adm-table-card-head">
            <h3 class="h3" style="margin:0">Ожидают регистрации · Предвыданные подписки</h3>
            <span class="chip ${pendingPhoneSubs.length ? "accent" : ""} num">Ожидают: ${pendingPhoneSubs.length} · Всего: ${phoneSubData.length}</span>
          </div>
          <div class="bb-table-scroll">
            <table class="bb-data-table adm-users-table adm-pregrant-table" aria-label="Предвыданные подписки по номеру телефона">
              <thead>
                <tr>
                  <th>Телефон</th>
                  <th>Тариф</th>
                  <th>Срок</th>
                  <th>Статус</th>
                  <th>Комментарий</th>
                  <th class="adm-col-actions">Действия</th>
                </tr>
              </thead>
              <tbody>
                ${phoneSubData.map((ps) => {
                  const isPend = ps.status === "pending";
                  const claimedDate = fmtShortDate(ps.claimedAt);
                  const statusHtml = isPend
                    ? `<span class="chip accent">Ожидает регистрации</span>`
                    : `<span class="chip">Активирована${ps.claimedByUserId ? ` · #${esc(ps.claimedByUserId)}` : ""}${claimedDate ? ` · ${esc(claimedDate)}` : ""}</span>`;
                  return `<tr>
                    <td class="adm-cell-primary" data-label="Телефон"><b class="num adm-phone-val">${esc(ps.phone || ("+" + ps.phoneDigits))}</b></td>
                    <td data-label="Тариф"><span class="adm-plan-pill is-${esc(ps.planId)}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(ps.planName || ps.planId)}</span></td>
                    <td class="num small adm-nowrap" data-label="Срок">${esc(ps.durationDays || 30)} дн.</td>
                    <td data-label="Статус">${statusHtml}</td>
                    <td class="small muted" data-label="Комментарий">${ps.note ? esc(ps.note) : "—"}</td>
                    <td class="adm-col-actions" data-label="Действия">
                      <div class="adm-tbl-actions">
                        ${isPend ? `<button type="button" class="adm-tbl-btn is-accent-soft" data-a="adm-phone-sub-extend" data-id="${esc(ps.phoneDigits)}" data-plan="${esc(ps.planId)}" title="Добавить ещё +30 дней к ожидающей подписке">+1 мес</button>` : ""}
                        <button type="button" class="adm-tbl-btn is-danger-quiet" data-a="adm-phone-sub-remove" data-id="${esc(ps.phoneDigits)}">${icon("trash")}<span>Удалить</span></button>
                      </div>
                    </td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>`
      : "";

    const ALL_ROLES = ["student", "tutor", "ai-user", "admin"];
    const ROLE_LABELS = { student: "student", tutor: "tutor", "ai-user": "ai-user", admin: "admin" };
    const ALL_PLANS = [
      ["free", "Бесплатный"],
      ["start", "Старт"],
      ["pro", "Про"],
      ["ultra", "Максимум"]
    ];
    const PLAN_LABELS = { free: "Бесплатный", start: "Старт", pro: "Про", ultra: "Максимум" };
    const userRolesOf = (u) => {
      if (u && Array.isArray(u.roles) && u.roles.length) {
        return u.roles.map((r) => String(r || "").toLowerCase()).filter((r) => ALL_ROLES.includes(r));
      }
      const single = String((u && u.role) || "student").toLowerCase();
      return [ALL_ROLES.includes(single) ? single : "student"];
    };

    const raw = state.data.users && state.data.users.users ? state.data.users.users : null;
    const items = raw
      ? raw.filter((u) => {
          const uRoles = userRolesOf(u);
          const uPlanId = String((u.subscription && u.subscription.planId) || "free").toLowerCase();
          if (roleFilter !== "all" && !uRoles.includes(roleFilter)) return false;
          if (planFilter !== "all" && uPlanId !== planFilter) return false;
          const linked = u.linked || {};
          const hasEmail = Boolean(String(u.email || "").trim());
          if (linkFilter === "verified" && !u.verified) return false;
          if (linkFilter === "top" && !u.bumped) return false;
          if (linkFilter === "has_email" && !hasEmail) return false;
          if (linkFilter === "no_email" && hasEmail) return false;
          if (linkFilter === "google" && !(linked.google && linked.google.connected)) return false;
          if (linkFilter === "github" && !(linked.github && linked.github.connected)) return false;
          if (linkFilter === "telegram" && !(linked.telegram && linked.telegram.connected)) return false;
          if (linkFilter === "blacklisted" && !u.blacklisted) return false;
          return matchesSearch([
            u.id,
            u.username,
            u.displayName,
            u.phone,
            u.phoneDigits,
            u.email,
            u.role,
            uRoles.join(" "),
            uPlanId,
            PLAN_LABELS[uPlanId] || "",
            u.authProvider,
            linked.telegram && linked.telegram.username
          ]);
        })
      : null;

    const countPillHtml = items
      ? `<span class="adm-count-pill small muted num">Показано: ${items.length} из ${raw.length}</span>`
      : "";

    const tb = `<div class="adm-toolbar adm-users-toolbar">
      <div class="row adm-users-toolbar-left">
        <input type="search" class="adm-search-inp" placeholder="Поиск по имени, телефону, почте, логину…" value="${esc(state.filters.searchQ)}" data-adm-input="search">
        <button type="button" class="btn ${state.usersFiltersOpen || activeFiltersCount > 0 ? "soft" : "ghost"} sm adm-filter-toggle-btn" data-a="adm-users-filters-toggle" aria-expanded="${state.usersFiltersOpen ? "true" : "false"}">
          ${icon("sliders")}<span>Фильтры</span>${activeFiltersCount > 0 ? `<span class="chip accent num">${activeFiltersCount}</span>` : ""}
        </button>
      </div>
      ${countPillHtml}
    </div>`;

    const filterPanelHTML = state.usersFiltersOpen
      ? `<div class="adm-filter-panel" role="region" aria-label="Фильтры пользователей">
          <div class="adm-filter-group">
            <span class="adm-filter-label">Роль:</span>
            <div class="adm-filter-pills">
              ${[["all", "Все пользователи"], ["admin", "Админы"], ["tutor", "Преподаватели"], ["student", "Студенты"], ["ai-user", "ИИ-пользователи"]].map(([val, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="userRole" data-v="${esc(val)}" aria-pressed="${roleFilter === val ? "true" : "false"}">${esc(lbl)}</button>`).join("")}
            </div>
          </div>
          <div class="adm-filter-group">
            <span class="adm-filter-label">Тариф ИИ:</span>
            <div class="adm-filter-pills">
              ${[["all", "Все тарифы"], ["free", "Бесплатный"], ["start", "Старт"], ["pro", "Про"], ["ultra", "Максимум"]].map(([val, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="userPlan" data-v="${esc(val)}" aria-pressed="${planFilter === val ? "true" : "false"}">${esc(lbl)}</button>`).join("")}
            </div>
          </div>
          <div class="adm-filter-group">
            <span class="adm-filter-label">Привязки и статус:</span>
            <div class="adm-filter-pills">
              ${[["all", "Все"], ["verified", "С галочкой ✓"], ["top", "В топе"], ["has_email", "Почта указана"], ["no_email", "Без почты"], ["google", "Google"], ["github", "GitHub"], ["telegram", "Telegram"], ["blacklisted", "В чёрном списке"]].map(([val, lbl]) => `<button type="button" class="adm-filter-btn" data-a="adm-filter" data-key="userLink" data-v="${esc(val)}" aria-pressed="${linkFilter === val ? "true" : "false"}">${esc(lbl)}</button>`).join("")}
            </div>
          </div>
          ${activeFiltersCount > 0 ? `<div class="row" style="justify-content:flex-end"><button type="button" class="btn ghost sm" data-a="adm-users-filters-reset">Сбросить фильтры</button></div>` : ""}
        </div>`
      : "";

    if (!raw) return `<div class="adm-wrap">${head}${tabs}${phoneSubCardHTML}${phoneSubListHTML}${tb}${filterPanelHTML}${renderLoadingOrError("users", "Нет данных")}</div>`;

    const selfId = state.user && state.user.id != null ? String(state.user.id) : "";
    const listHTML = items.length
      ? `<div class="adm-table-card">
          <div class="bb-table-scroll">
            <table class="bb-data-table adm-users-table is-main-users" aria-label="Таблица пользователей">
              <thead>
                <tr>
                  <th>Пользователь</th>
                  <th>Контакты</th>
                  <th>Роли</th>
                  <th>Подписка ИИ</th>
                  <th>Лимиты ИИ (5ч / 7д)</th>
                  <th>Баланс и статус</th>
                  <th class="adm-col-actions">Действия</th>
                </tr>
              </thead>
              <tbody>
                ${items.map((u) => {
                  const uRoles = userRolesOf(u);
                  const curRoles = Array.isArray(state.drafts.userRoles[u.id]) && state.drafts.userRoles[u.id].length
                    ? state.drafts.userRoles[u.id]
                    : uRoles;
                  const rolesDirty = curRoles.slice().sort().join(",") !== uRoles.slice().sort().join(",");
                  const subObj = u.subscription && typeof u.subscription === "object" ? u.subscription : {};
                  const uPlanId = String(subObj.planId || "free").toLowerCase();
                  const curPlanId = state.drafts.userPlan[u.id] || uPlanId;
                  const planDirty = curPlanId !== uPlanId;
                  const planLabel = subObj.planName || PLAN_LABELS[uPlanId] || "Бесплатный";
                  const expRaw = String(subObj.expiresAt || "").trim();
                  const expShort = fmtShortDate(expRaw);
                  const expMs = expRaw ? Date.parse(expRaw) : NaN;
                  const isExpired = subObj.status === "expired" || (uPlanId !== "free" && Number.isFinite(expMs) && expMs < Date.now());
                  const isExpSoon = uPlanId !== "free" && Number.isFinite(expMs) && expMs >= Date.now() && (expMs - Date.now()) <= 3 * 24 * 60 * 60 * 1000;
                  const expBadgeHTML = (uPlanId !== "free" && expShort)
                    ? `<span class="adm-plan-exp num${isExpSoon ? " is-warn" : ""}" title="Действует до ${esc(fmtDate(expRaw))}">до ${esc(expShort)}</span>`
                    : (isExpired && expShort
                      ? `<span class="adm-plan-exp is-expired num" title="Истекла ${esc(fmtDate(expRaw))}">истекла ${esc(expShort)}</span>`
                      : `<span class="adm-plan-exp is-free">без срока</span>`);
                  const extendDisabled = curPlanId === "free";
                  const extendTitle = extendDisabled
                    ? "Сначала выберите платный тариф (Старт, Про или Максимум)"
                    : (curPlanId === uPlanId && expShort && !isExpired
                      ? `Добавить +30 дней к текущему сроку (сейчас до ${expShort})`
                      : `Подключить «${PLAN_LABELS[curPlanId] || curPlanId}» на 1 месяц (30 дней)`);
                  const wObj = u.wallet && typeof u.wallet === "object" ? u.wallet : {};
                  const balRub = Number(wObj.balanceRub || 0);
                  const frozenRub = Number(wObj.frozenRub || 0);
                  const linked = u.linked || {};
                  const gg = linked.google || {};
                  const gh = linked.github || {};
                  const tg = linked.telegram || {};
                  const isSelf = selfId && String(u.id) === selfId;
                  const uLabel = u.displayName || u.username;
                  const avatarChar = String(uLabel || "?").trim().charAt(0).toUpperCase() || "?";
                  const avatarTone = uRoles.includes("admin")
                    ? "is-admin"
                    : (uRoles.includes("tutor")
                      ? "is-tutor"
                      : (uRoles.includes("ai-user") ? "is-ai-user" : "is-student"));
                  const emailHtml = u.email
                    ? `<span class="adm-email-val">${esc(u.email)}</span>`
                    : `<span class="adm-info-missing">Почта не указана</span>`;
                  const phoneHtml = u.phone
                    ? `<b class="num adm-phone-val">${esc(u.phone)}</b>`
                    : `<span class="adm-info-missing">Телефон не указан</span>`;
                  const linkedBadges = [];
                  if (gg.connected) linkedBadges.push(`<span class="adm-link-pill is-on" title="${esc(gg.email || "Google привязан")}">Google ✓</span>`);
                  if (gh.connected) linkedBadges.push(`<span class="adm-link-pill is-on" title="${esc(gh.email || gh.handle || "GitHub привязан")}">GitHub ✓</span>`);
                  if (tg.connected) linkedBadges.push(`<span class="adm-link-pill is-on" title="${esc(tg.username || "Telegram привязан")}">Telegram ${tg.username ? esc(tg.username) : "✓"}</span>`);
                  const linkedRowHtml = linkedBadges.length ? `<div class="adm-link-row">${linkedBadges.join("")}</div>` : "";
                  const createdShort = fmtShortDate(u.createdAt) || fmtDate(u.createdAt);
                  const isVer = !!u.verified;
                  const isTop = !!u.bumped;
                  const topUntilStr = fmtShortDate(u.bumpedUntil);
                  const verifyCtrl = isVer
                    ? `<div class="adm-status-row"><span class="adm-verify-pill is-on">Проверен ✓</span><button type="button" class="adm-tbl-btn is-chip-action is-quiet-danger" data-a="adm-user-verify-toggle" data-id="${esc(u.id)}" data-v="0">Снять галочку</button></div>`
                    : `<button type="button" class="adm-tbl-btn is-outline-confirm adm-status-full-btn" data-a="adm-user-verify-toggle" data-id="${esc(u.id)}" data-v="1">Выдать галочку ✓</button>`;
                  const topCtrl = isTop
                    ? `<div class="adm-status-row is-top-row"><span class="adm-top-pill is-on" title="${u.bumpedUntil ? "В топе до " + esc(fmtDate(u.bumpedUntil)) : "В топе"}">В топе${topUntilStr ? ` до ${esc(topUntilStr)}` : ""}</span><div class="adm-status-btn-pair"><button type="button" class="adm-tbl-btn is-chip-action" data-a="adm-user-top-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-until="${esc(u.bumpedUntil || "")}">Срок</button><button type="button" class="adm-tbl-btn is-chip-action is-quiet-danger" data-a="adm-user-top-clear" data-id="${esc(u.id)}">Убрать из топа</button></div></div>`
                    : `<button type="button" class="adm-tbl-btn is-outline-accent adm-status-full-btn" data-a="adm-user-top-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-until="">Поднять в топ</button>`;
                  return `<tr class="${u.blacklisted ? "is-blacklisted-row" : ""}">
                    <td class="adm-cell-primary adm-cell-ident" data-label="Пользователь">
                      <div class="adm-user-ident">
                        <span class="adm-user-avatar ${avatarTone}" aria-hidden="true">${esc(avatarChar)}</span>
                        <div class="adm-user-ident-body">
                          <div class="adm-user-name-cell">
                            <b class="adm-user-name">${esc(uLabel)}</b>
                            <span class="adm-id-inline num">#${esc(u.id)}</span>
                            ${u.blacklisted ? `<span class="adm-bl-pill" title="${esc(u.blacklistReason || "В чёрном списке")}">ЧС</span>` : ""}
                          </div>
                          <div class="adm-user-sub">
                            <span>${esc(u.username)}</span>
                            <span class="adm-dot-sep" aria-hidden="true">·</span>
                            <span class="num" title="${esc(fmtDate(u.createdAt))}">${esc(createdShort)}</span>
                          </div>
                        </div>
                      </div>
                    </td>
                    <td class="adm-cell-block adm-cell-contacts" data-label="Контакты">
                      <div class="adm-user-contact-cell">
                        ${phoneHtml}
                        ${emailHtml}
                        ${linkedRowHtml}
                      </div>
                    </td>
                    <td class="adm-cell-block adm-cell-roles" data-label="Роли">
                      <div class="adm-roles-cell">
                        <div class="adm-roles-toggle-wrap" role="group" aria-label="Роли пользователя ${esc(uLabel)}">
                          ${ALL_ROLES.map((r) => {
                            const on = curRoles.includes(r);
                            const lockSelfAdm = isSelf && r === "admin";
                            return `<button type="button" class="adm-role-toggle is-${esc(r)}${on ? " is-on" : ""}" data-a="adm-user-role-toggle" data-id="${esc(u.id)}" data-role="${esc(r)}" aria-pressed="${on ? "true" : "false"}"${lockSelfAdm ? ' disabled title="Нельзя снять роль admin с себя"' : ""}>${esc(ROLE_LABELS[r])}</button>`;
                          }).join("")}
                        </div>
                        ${rolesDirty ? `<button type="button" class="adm-tbl-btn is-primary adm-roles-save-btn" data-a="adm-user-role-apply" data-id="${esc(u.id)}">Сохранить</button>` : ""}
                      </div>
                    </td>
                    <td class="adm-cell-block adm-cell-plan" data-label="Подписка ИИ">
                      <div class="adm-plan-cell">
                        <div class="adm-plan-head">
                          <span class="adm-plan-pill is-${esc(uPlanId)}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(planLabel)}</span>
                          ${expBadgeHTML}
                        </div>
                        <div class="adm-plan-ctrl-row">
                          <select class="adm-tbl-select" data-adm-change="user-plan" data-id="${esc(u.id)}" aria-label="Тариф пользователя ${esc(uLabel)}">
                            ${ALL_PLANS.map(([pid, plbl]) => `<option value="${esc(pid)}"${curPlanId === pid ? " selected" : ""}>${esc(plbl)}</option>`).join("")}
                          </select>
                          ${planDirty ? `<button type="button" class="adm-tbl-btn is-primary" data-a="adm-user-plan-apply" data-id="${esc(u.id)}">Сохранить</button>` : ""}
                          <button type="button" class="adm-tbl-btn is-accent-soft adm-plan-extend-btn" data-a="adm-user-plan-extend" data-id="${esc(u.id)}"${extendDisabled ? " disabled" : ""} title="${esc(extendTitle)}">+ Продлить</button>
                        </div>
                      </div>
                    </td>
                    <td class="adm-cell-block adm-cell-quota" data-label="Лимиты ИИ (5ч / 7д)">
                      ${renderUserAiQuotaCell(u, uLabel)}
                    </td>
                    <td class="adm-cell-block adm-cell-balance" data-label="Баланс и статус">
                      <div class="adm-bal-status-cell">
                        <div class="adm-bal-strip">
                          <div class="adm-bal-num-col">
                            <b class="num adm-bal-amount">${fmtRub(balRub)}</b>
                            ${frozenRub > 0 ? `<span class="adm-bal-frozen num">резерв ${fmtRub(frozenRub)}</span>` : ""}
                          </div>
                          <button type="button" class="adm-tbl-btn is-chip-action" data-a="adm-user-balance-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-balance="${esc(balRub)}">± Баланс</button>
                        </div>
                        <div class="adm-status-strip">
                          ${verifyCtrl}
                          ${topCtrl}
                        </div>
                      </div>
                    </td>
                    <td class="adm-col-actions" data-label="Действия">
                      <div class="adm-tbl-actions">
                        ${u.blacklisted
                          ? `<button type="button" class="adm-tbl-btn is-outline-neutral" data-a="adm-blacklist-remove" data-id="${esc(u.blacklistId || u.phoneDigits || u.id)}">Из ЧС</button>`
                          : `<button type="button" class="adm-tbl-btn is-outline-neutral" data-a="adm-user-blacklist-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" data-phone="${esc(u.phone || "")}"${isSelf ? " disabled" : ""}>В ЧС</button>`}
                        <button type="button" class="adm-tbl-btn is-icon is-outline-danger" data-a="adm-user-delete-open" data-id="${esc(u.id)}" data-name="${esc(uLabel)}" aria-label="Удалить пользователя ${esc(uLabel)}" title="${isSelf ? "Нельзя удалить текущий аккаунт" : "Удалить пользователя"}"${isSelf ? " disabled" : ""}>${icon("trash")}</button>
                      </div>
                    </td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>
        </div>`
      : `<div class="adm-empty"><b>Пользователи не найдены</b><span>Попробуйте изменить запрос поиска или сбросить фильтры.</span></div>`;
    return `<div class="adm-wrap">${head}${tabs}${phoneSubCardHTML}${phoneSubListHTML}${tb}${filterPanelHTML}${listHTML}</div>`;
  }

  function renderSystem() {
    const sub = state.subTabs["admin-system"] || "ops";
    const head = sectionHeaderHTML("Администрирование", "Система", "admin-system");
    const tabs = subTabsHTML("admin-system", [
      ["ops", "Инфраструктура и Ops"],
      ["scheduler", "Планировщик и бэкапы"],
      ["outbox", "Outbox"]
    ]);

    if (sub === "scheduler") {
      const sched = state.data.scheduler;
      const ops = state.data.ops;
      const snaps = state.data.snapshots;
      if (!sched && !ops) return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("scheduler", "Нет данных")}</div>`;
      const bkp = (ops && ops.backups) || {};
      const snapList = (snaps && Array.isArray(snaps.snapshots)) ? snaps.snapshots : [];
      const recentFiles = Array.isArray(bkp.recentFiles) ? bkp.recentFiles : [];
      const displaySnaps = snapList.length ? snapList : recentFiles;
      const snapsCount = snapList.length || Number(bkp.filesCount || recentFiles.length || 0);
      return `<div class="adm-wrap">${head}${tabs}
        <div class="adm-ops-grid">
          <div class="adm-ops-card">
            <div class="row between"><b>Фоновый планировщик</b>${statusBadgeHTML(sched && sched.enabled ? "verified" : "pending")}</div>
            <div class="adm-kv-list">
              <div class="adm-kv-row"><span class="adm-kv-key">Статус</span><span class="adm-kv-val">${sched && sched.running ? "Работает" : "Остановлен"}</span></div>
              <div class="adm-kv-row"><span class="adm-kv-key">Тиков выполнено</span><span class="adm-kv-val num">${Number(sched && sched.ticksTotal) || 0}</span></div>
              <div class="adm-kv-row"><span class="adm-kv-key">Интервал</span><span class="adm-kv-val num">${Number(sched && sched.intervalSec) || 60} с</span></div>
            </div>
            <div class="adm-item-actions">
              <button type="button" class="btn sm" data-a="adm-run-scheduler">Запустить тик сейчас</button>
            </div>
          </div>
          <div class="adm-ops-card">
            <div class="row between"><b>Резервные копии и алерты</b>${statusBadgeHTML(bkp.enabled ? "verified" : "pending")}</div>
            <div class="adm-kv-list">
              <div class="adm-kv-row"><span class="adm-kv-key">Движок</span><span class="adm-kv-val">${esc(bkp.backupEngine || "builtin")}</span></div>
              <div class="adm-kv-row"><span class="adm-kv-key">Последний бэкап</span><span class="adm-kv-val num">${fmtDate(bkp.lastBackupAt || bkp.lastRunAt)}</span></div>
              <div class="adm-kv-row"><span class="adm-kv-key">Снапшотов</span><span class="adm-kv-val num">${snapsCount}</span></div>
            </div>
            <div class="adm-item-actions">
              <button type="button" class="btn confirm sm" data-a="adm-run-backup">Создать бэкап</button>
              <button type="button" class="btn ghost sm" data-a="adm-test-alert">Тестовый алерт в TG</button>
            </div>
          </div>
        </div>
        ${displaySnaps.length ? `<div class="adm-section-card">
          <h2 class="h3" style="margin:0">Снапшоты БД</h2>
          <div class="adm-list">${displaySnaps.slice(0, 20).map((sn) => {
            const bytes = Number(sn.sizeBytes || sn.totalBytes || sn.dataAddedPackedBytes || 0);
            const sizeStr = sn.sizeLabel || (bytes > 0 ? (Math.round(bytes / 1024) + " КБ") : "");
            const snapName = sn.shortId || sn.id || sn.file || sn.filename || sn.name || "snapshot";
            return `<div class="adm-kv-row">
              <span class="adm-kv-key"><code>${esc(snapName)}</code></span>
              <span class="adm-kv-val num">${fmtDate(sn.createdAt || sn.time)}${sizeStr ? ` · ${esc(sizeStr)}` : ""}</span>
            </div>`;
          }).join("")}</div>
        </div>` : ""}
      </div>`;
    }

    if (sub === "outbox") {
      const raw = state.data.outbox && state.data.outbox.events ? state.data.outbox.events : null;
      if (!raw) return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("outbox", "Нет данных")}</div>`;
      const listHTML = raw.length
        ? `<div class="adm-list">${raw.map((ev) => `<div class="adm-item-card">
            <div class="adm-item-top">
              <div class="adm-item-title">
                <b>${esc(ev.eventType)}</b>
                ${statusBadgeHTML(ev.status)}
              </div>
              <span class="small muted num">${fmtDate(ev.createdAt)}</span>
            </div>
            <div class="adm-item-meta">
              <span>Topic: <code>${esc(ev.topic)}</code></span>
              <span>Key: <code>${esc(ev.partitionKey)}</code></span>
            </div>
          </div>`).join("")}</div>`
        : `<div class="adm-empty"><b>Событий в outbox пока нет</b></div>`;
      return `<div class="adm-wrap">${head}${tabs}${listHTML}</div>`;
    }

    const ops = state.data.ops;
    const arch = state.data.architecture;
    if (!ops) return `<div class="adm-wrap">${head}${tabs}${renderLoadingOrError("ops", "Нет данных")}</div>`;
    const pay = ops.payments || {};
    const mon = ops.monitoring || {};
    const sec = ops.security || {};
    const otp = ops.otpDelivery || {};
    const cardsHTML = `<div class="adm-ops-grid">
      <div class="adm-ops-card">
        <b>Эквайринг и выплаты</b>
        <div class="adm-kv-list">
          <div class="adm-kv-row"><span class="adm-kv-key">Провайдер оплаты</span><span class="adm-kv-val">${esc(pay.provider && pay.provider !== "none" ? pay.provider : "Не подключён")}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Т-Касса</span><span class="adm-kv-val">${pay.tbankConfigured ? "Настроена" : "Выкл"}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">ЮKassa</span><span class="adm-kv-val">${(pay.yookassaConfigured || pay.configured) ? "Настроена" : "Выкл"}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Pally</span><span class="adm-kv-val">${pay.pallyConfigured ? "Настроена" : "Выкл"}</span></div>
        </div>
      </div>
      <div class="adm-ops-card">
        <b>Безопасность и OTP</b>
        <div class="adm-kv-list">
          <div class="adm-kv-row"><span class="adm-kv-key">Rate Limiter</span><span class="adm-kv-val">${esc(sec.rateLimiterStore || "memory")}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">OTP Store</span><span class="adm-kv-val">${esc(sec.otpStore || "memory")}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">TG Gateway</span><span class="adm-kv-val">${otp.telegramGatewayConfigured ? "Активен" : "Бот/Выкл"}</span></div>
        </div>
      </div>
      <div class="adm-ops-card">
        <b>Мониторинг 5xx и бэкапы</b>
        <div class="adm-kv-list">
          <div class="adm-kv-row"><span class="adm-kv-key">Всего 5xx</span><span class="adm-kv-val num">${Number(mon.total5xx) || 0}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Алертов в TG</span><span class="adm-kv-val num">${Number(mon.alertsSent) || 0}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Sentry</span><span class="adm-kv-val">${mon.sentryEnabled ? "Вкл" : "Выкл"}</span></div>
          <div class="adm-kv-row"><span class="adm-kv-key">Бэкап-движок</span><span class="adm-kv-val">${esc((ops.backups && ops.backups.backupEngine) || "auto")}</span></div>
        </div>
      </div>
    </div>`;
    const layers = (arch && Array.isArray(arch.layers)) ? arch.layers : [];
    const layersHTML = layers.length && EGE.kit && typeof EGE.kit.serviceBoundaryCardHTML === "function"
      ? `<div class="adm-section-card"><h2 class="h3" style="margin:0">Слои архитектуры</h2><div class="adm-ops-grid">${layers.map((l) => EGE.kit.serviceBoundaryCardHTML(l)).join("")}</div></div>`
      : "";
    return `<div class="adm-wrap">${head}${tabs}${cardsHTML}${layersHTML}</div>`;
  }

  function view(tabId) {
    if (tabId === "admin-ai" && EGE._adminAi && typeof EGE._adminAi.render === "function") {
      return EGE._adminAi.render({
        state,
        sectionHeaderHTML,
        subTabsHTML,
        renderLoadingOrError,
        fmtRub
      });
    }
    if (tabId === "admin-notifications" && EGE._adminNotifications && typeof EGE._adminNotifications.render === "function") {
      return EGE._adminNotifications.render({
        state,
        sectionHeaderHTML,
        subTabsHTML,
        renderLoadingOrError
      });
    }
    if (tabId === "admin-disputes") return renderDisputes();
    if (tabId === "admin-tutors") return renderUsers();
    if (tabId === "admin-finance") return renderFinance();
    if (tabId === "admin-feedback") return renderFeedback();
    if (tabId === "admin-users") return renderUsers();
    if (tabId === "admin-system") return renderSystem();
    return renderOverview();
  }

  function dismissModal() {
    if (!state.modal) return false;
    state.modal = null;
    renderModal();
    return true;
  }

  function modalHTML() {
    const m = state.modal;
    if (!m) return "";
    if (m.kind === "file-preview") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="${esc(m.title || "Предпросмотр")}">
        <div class="modal-card sheet-modal" data-sheet-kind="adm">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Вложение</div><b>${esc(m.title || "Документ")}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <div class="adm-preview-box">
              ${m.fileKind === "img"
                ? `<img class="adm-preview-img" src="${esc(m.url)}" alt="${esc(m.title || "")}">`
                : `<iframe class="adm-preview-frame" src="${esc(m.url)}" title="${esc(m.title || "PDF")}"></iframe>`}
            </div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <a class="btn ghost sm" href="${esc(m.url)}" target="_blank" rel="noopener">Открыть в новой вкладке</a>
              <button type="button" class="btn sm" data-a="adm-modal-close">Закрыть</button>
            </div>
          </div>
        </div>
      </div>`;
    }
    if (m.kind === "direct-refund") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Возврат платежа">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-direct-refund">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">ЮKassa / Т-Касса / Pally</div><b>Возврат по платежу ${esc(m.id)}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <div class="field"><label for="adm-ref-amt">Сумма возврата (₽)</label><input id="adm-ref-amt" name="amount" type="number" min="1" max="200000" class="input" value="${esc(m.amount || "")}"></div>
            <div class="field"><label for="adm-ref-reason">Причина возврата</label><textarea id="adm-ref-reason" name="reason" rows="3" class="input" placeholder="Например: отмена урока по согласованию"></textarea></div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn sm">Оформить возврат</button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "payout-dispatch") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Отправка выплаты">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-payout-dispatch">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Выплата НПД</div><b>Отправить выплату ${esc(m.id)}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <p class="small muted" style="margin:0">Оставьте поля пустыми, чтобы использовать сохранённые реквизиты преподавателя.</p>
            <div class="field"><label for="adm-disp-sbp">Телефон СБП (опционально)</label><input id="adm-disp-sbp" name="sbpPhone" type="text" class="input" placeholder="+79991234567"></div>
            <div class="field"><label for="adm-disp-bank">ID банка СБП (опционально)</label><input id="adm-disp-bank" name="sbpBankId" type="text" class="input" placeholder="100000000111"></div>
            <div class="field"><label for="adm-disp-card">Номер карты РФ (опционально)</label><input id="adm-disp-card" name="cardNumber" type="text" class="input" placeholder="2200..."></div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn confirm sm">Отправить</button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "npd-register") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Чек ФНС НПД">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-npd-register">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">ФНС Мой Налог</div><b>Сформировать чек для ${esc(m.id)}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <div class="field"><label for="adm-npd-inn">ИНН самозанятого (опционально)</label><input id="adm-npd-inn" name="tutorInn" type="text" class="input" placeholder="12 цифр"></div>
            <div class="field"><label for="adm-npd-url">Ссылка на ручной чек (опционально)</label><input id="adm-npd-url" name="receiptUrl" type="url" class="input" placeholder="https://lknpd.nalog.ru/..."></div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn sm">Зарегистрировать чек</button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "user-delete") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Удаление пользователя">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-user-delete-confirm">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Опасное действие</div><b>Удалить пользователя #${esc(m.id)}?</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <p class="small ink2" style="margin:0">
              Аккаунт <b>${esc(m.name || ("#" + m.id))}</b>, его сессии и привязанные входы будут удалены безвозвратно.
            </p>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn sm adm-danger-btn">${icon("trash")}<span>Удалить навсегда</span></button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "user-blacklist") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Блокировка пользователя">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-user-blacklist-confirm">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Чёрный список</div><b>Заблокировать ${esc(m.name || ("#" + m.id))}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <p class="small ink2" style="margin:0">
              Пользователь${m.phone ? ` (${esc(m.phone)})` : ""} будет внесён в чёрный список и потеряет доступ к сайту.
            </p>
            <div class="field"><label for="adm-bl-reason">Причина блокировки</label><textarea id="adm-bl-reason" name="reason" rows="3" class="input" placeholder="Например: нарушение правил платформы"></textarea></div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn sm adm-danger-btn">${icon("shield")}<span>Добавить в ЧС</span></button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "user-balance") {
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Корректировка баланса">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-user-balance-submit">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Кошелёк пользователя</div><b>Баланс ${esc(m.name || ("#" + m.id))}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <div class="small muted">Текущий баланс: <b class="num" style="color:var(--ink)">${fmtRub(m.balance || 0)}</b></div>
            <div class="field">
              <label for="adm-bal-op">Операция</label>
              <select id="adm-bal-op" name="op" class="input">
                <option value="credit">Начислить (+)</option>
                <option value="debit">Списать (−)</option>
              </select>
            </div>
            <div class="field">
              <label for="adm-bal-amt">Сумма (₽)</label>
              <input id="adm-bal-amt" name="amount" type="number" min="1" max="500000" step="1" class="input num" placeholder="Например: 1000" required>
            </div>
            <div class="field">
              <label for="adm-bal-reason">Комментарий (в историю операций)</label>
              <input id="adm-bal-reason" name="reason" type="text" maxlength="240" class="input" placeholder="Например: Ручное пополнение администратором">
            </div>
            <div class="row" style="justify-content:flex-end;gap:8px">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              <button type="submit" class="btn sm">Применить</button>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "user-ai-quota") {
      const r5Eta = fmtQuotaResetShort(m.resetIn5hSec);
      const r7Eta = fmtQuotaResetShort(m.resetIn7dSec);
      const resetNote = m.quotaResetAt ? fmtDate(m.quotaResetAt) : "";
      const has5Active = Boolean(m.has5hLimit) && Number(m.limit5hRub) > 0;
      const lim7Val = Number(m.limit7dRub) || 0;
      const gWin = String(m.grantWindow || "7d");
      const gAmtStr = String(m.grantAmount || "");
      const isFreePlan = String(m.planId || "free") === "free";
      const presets = [
        ["7d", "100", "+100 ₽"],
        ["7d", "500", "+500 ₽"],
        ["7d", "1000", "+1 000 ₽"],
        ["pack", "1", "+1× тариф"]
      ];
      const inputGrantVal = gWin === "pack" ? "" : gAmtStr;
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Скрытый ИИ-бюджет пользователя">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-user-ai-quota-submit">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Скрытый ИИ-бюджет (API)</div><b>Лимиты ИИ: ${esc(m.name || ("#" + m.id))}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            <div class="row" style="gap:8px;flex-wrap:wrap;align-items:center">
              <span class="adm-plan-pill is-${esc(m.planId || "free")}"><i class="adm-plan-dot" aria-hidden="true"></i>${esc(m.planName || "Бесплатный")}</span>
              ${m.isCustomQuota ? `<span class="adm-quota-custom-pill">Индивидуальные лимиты</span>` : `<span class="small muted">По правилам тарифа</span>`}
              ${resetNote ? `<span class="small muted num">Сброшен вручную: ${esc(resetNote)}</span>` : ""}
            </div>
            <div class="adm-quota-summary-grid">
              <div class="adm-quota-summary-box">
                <div class="small muted">5-часовое окно</div>
                <b class="num">${has5Active ? `${esc(fmtQuotaRubVal(m.remaining5hRub))} / ${esc(fmtQuotaRubVal(m.limit5hRub))} ₽ (${m.remaining5hPct}%)` : (m.has5hLimit ? "Без лимита (0 ₽)" : "Отключено")}</b>
                <div class="small muted num">Потрачено: ${esc(fmtQuotaRubVal(m.used5hRub))} ₽${r5Eta ? ` · ↻ ${esc(r5Eta)}` : ""}</div>
              </div>
              <div class="adm-quota-summary-box">
                <div class="small muted">Недельное окно (7д)</div>
                <b class="num">${lim7Val > 0 ? `${esc(fmtQuotaRubVal(m.remaining7dRub))} / ${esc(fmtQuotaRubVal(m.limit7dRub))} ₽ (${m.remaining7dPct}%)` : "Без лимита (0 ₽)"}</b>
                <div class="small muted num">Потрачено: ${esc(fmtQuotaRubVal(m.used7dRub))} ₽${r7Eta ? ` · ↻ ${esc(r7Eta)}` : ""}</div>
              </div>
            </div>
            ${isFreePlan ? `<div class="adm-quota-free-warn" role="status">У пользователя тариф «Бесплатный» — платные модели закрыты тарифом. Чтобы он мог расходовать выданный лимит, переключите тариф минимум на «Старт».</div>` : ""}
            <div class="adm-quota-grant-box">
              <div class="adm-quota-grant-head">
                <div>
                  <b>Выдать доп. лимит (пропорционально)</b>
                  <div class="small muted">Прибавляет к обоим окнам — текущий остаток не тратится</div>
                </div>
              </div>
              <div class="adm-quota-presets" role="group" aria-label="Быстрое начисление лимита">
                ${presets.map(([w, a, lbl]) => {
                  const active = gWin === w && gAmtStr === a;
                  return `<button type="button" class="adm-tbl-btn is-chip-action adm-quota-preset-btn${active ? " is-active" : ""}" data-a="adm-user-quota-grant-preset" data-win="${esc(w)}" data-amt="${esc(a)}">${esc(lbl)}</button>`;
                }).join("")}
              </div>
              <div class="adm-quota-grant-row">
                <input id="adm-uq-grant" type="number" min="1" max="10000000" step="any" class="input num" data-adm-input="user-quota-grant" value="${esc(inputGrantVal)}" placeholder="${gWin === "pack" ? "Выбран пакет +1× тариф" : "Доп. сумма к 7д (₽), напр. 500"}">
                <button type="button" class="btn sm" data-a="adm-user-quota-grant-apply" data-id="${esc(m.id)}">+ Выдать</button>
              </div>
              <label class="adm-lim-check">
                <input type="checkbox" data-adm-change="user-quota-grant-reset"${m.grantResetUsage !== false ? " checked" : ""}>
                <span>Сбросить текущий расход и таймеры (5ч и 7д → 100%)</span>
              </label>
              <div id="adm-uq-grant-preview" class="adm-quota-preview">${renderQuotaGrantPreviewHTML(m)}</div>
            </div>
            <div class="adm-quota-manual-head">
              <label class="adm-lim-check">
                <input type="checkbox" name="has5hLimit"${m.has5hLimit ? " checked" : ""} data-adm-change="user-quota-has5h">
                <span>Ограничивать 5-часовое окно</span>
              </label>
              <label class="adm-lim-check">
                <input type="checkbox" data-adm-change="user-quota-sync"${m.syncRatio !== false ? " checked" : ""}>
                <span>Сохранять пропорцию 5ч ↔ 7д</span>
              </label>
            </div>
            <div class="adm-quota-fields-grid">
              <div class="field">
                <label for="adm-uq-5h">5-часовой бюджет (₽)</label>
                <input id="adm-uq-5h" name="limit5hRub" type="number" min="0" max="1000000" step="any" class="input num" data-adm-input="user-quota-5h" value="${esc(Number(m.limit5hRub || 0))}" placeholder="0">
                <span class="small muted num">По тарифу: ${esc(fmtQuotaRubVal(m.defaultLimit5hRub))} ₽ (0 — без лимита)</span>
              </div>
              <div class="field">
                <label for="adm-uq-7d">Недельный бюджет 7д (₽)</label>
                <input id="adm-uq-7d" name="limit7dRub" type="number" min="0" max="10000000" step="any" class="input num" data-adm-input="user-quota-7d" value="${esc(Number(m.limit7dRub || 0))}" placeholder="0">
                <span class="small muted num">По тарифу: ${esc(fmtQuotaRubVal(m.defaultLimit7dRub))} ₽ (0 — без лимита)</span>
              </div>
            </div>
            <div class="row between" style="gap:8px;flex-wrap:wrap;padding-top:4px">
              <div class="row" style="gap:8px;flex-wrap:wrap">
                <button type="button" class="btn soft sm" data-a="adm-user-quota-reset-usage" data-id="${esc(m.id)}">Сбросить расход сейчас</button>
                ${m.isCustomQuota ? `<button type="button" class="btn ghost sm" data-a="adm-user-quota-clear" data-id="${esc(m.id)}">Вернуть по тарифу</button>` : ""}
              </div>
              <div class="row" style="gap:8px;flex-wrap:wrap;margin-left:auto">
                <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
                <button type="submit" class="btn sm">Сохранить лимиты</button>
              </div>
            </div>
          </div>
        </form>
      </div>`;
    }
    if (m.kind === "user-top") {
      const todayYmd = addDaysYmd(0);
      const curYmd = m.untilDate || (m.until ? String(m.until).slice(0, 10) : addDaysYmd(7));
      const curUntilShort = fmtShortDate(m.until);
      const previewShort = fmtShortDate(curYmd);
      const presetDays = Number(m.presetDays || 0);
      return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="Поднять пользователя в топ">
        <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-user-top-submit">
          <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
            <span class="sheet-grabber"></span>
          </div>
          <div class="sheet-head">
            <div class="stack" style="gap:2px"><div class="eyebrow">Продвижение в поиске</div><b>Поднять в топ: ${esc(m.name || ("#" + m.id))}</b></div>
            <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
          </div>
          <div class="sheet-body stack" style="gap:12px">
            ${curUntilShort ? `<div class="small muted">Сейчас в топе до: <b class="num" style="color:var(--ink)">${esc(curUntilShort)}</b></div>` : `<div class="small muted">Выберите срок или конкретную дату, до которой пользователь будет закреплён в топе каталога.</div>`}
            <div class="adm-top-presets" role="group" aria-label="Быстрый выбор срока">
              ${[[1, "1 день"], [3, "3 дня"], [7, "7 дней"], [14, "14 дней"], [30, "30 дней"]].map(([days, lbl]) => `<button type="button" class="btn ${presetDays === days ? "" : "soft"} sm" data-a="adm-user-top-preset" data-days="${days}">${esc(lbl)}</button>`).join("")}
            </div>
            <div class="field">
              <label for="adm-top-until">В топе до даты (включительно)</label>
              <input id="adm-top-until" name="untilDate" type="date" class="input num" value="${esc(curYmd)}" min="${esc(todayYmd)}" data-adm-input="user-top-date" required>
            </div>
            <div id="adm-top-preview" class="small muted">Будет в топе до <b class="num" style="color:var(--ink)">${esc(previewShort || curYmd)}</b> (включительно).</div>
            <div class="row" style="justify-content:flex-end;gap:8px;flex-wrap:wrap">
              <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
              ${m.until ? `<button type="button" class="btn ghost sm" data-a="adm-user-top-clear" data-id="${esc(m.id)}" data-close="1">Убрать из топа</button>` : ""}
              <button type="submit" class="btn confirm sm">Поднять в топ</button>
            </div>
          </div>
        </form>
      </div>`;
    }
    return `<div class="modal-back is-sheet-back" role="dialog" aria-modal="true" aria-label="${esc(m.title || "Подтверждение")}">
      <form class="modal-card sheet-modal" data-sheet-kind="adm" data-f="adm-note-action">
        <div class="sheet-grabber-zone" data-sheet-drag="1" role="button" tabindex="0" data-a="adm-modal-close" aria-label="Свернуть окно">
          <span class="sheet-grabber"></span>
        </div>
        <div class="sheet-head">
          <div class="stack" style="gap:2px"><div class="eyebrow">Подтверждение действия</div><b>${esc(m.title || "Обновить статус")}</b></div>
          <button type="button" class="icon-btn sm" data-a="adm-modal-close" aria-label="Закрыть">${icon("x")}</button>
        </div>
        <div class="sheet-body stack" style="gap:12px">
          <div class="field"><label for="adm-note-inp">Комментарий / заметка (опционально)</label><textarea id="adm-note-inp" name="note" rows="3" class="input" placeholder="Комментарий администратора…"></textarea></div>
          <div class="row" style="justify-content:flex-end;gap:8px">
            <button type="button" class="btn ghost sm" data-a="adm-modal-close">Отмена</button>
            <button type="submit" class="btn ${m.tone === "confirm" ? "confirm" : ""} sm">${esc(m.submitLabel || "Подтвердить")}</button>
          </div>
        </div>
      </form>
    </div>`;
  }

  async function runAction(fn, reloadTab, okMsg) {
    try {
      const res = await fn();
      const msg = typeof okMsg === "function" ? okMsg(res) : okMsg;
      if (msg) toast(msg);
      if (reloadTab) {
        const keepActive = new Set(activeKeysForTab(reloadTab));
        const clearInactive = (keys) => keys.forEach((k) => { if (!keepActive.has(k)) state.data[k] = null; });
        if (reloadTab === "admin-disputes") { clearInactive(["disputes", "requests"]); }
        else if (reloadTab === "admin-tutors") { clearInactive(["tutors", "verifications", "applications"]); }
        else if (reloadTab === "admin-finance") { clearInactive(["payouts", "payments", "refunds", "npdReceipts"]); }
        else if (reloadTab === "admin-feedback") { clearInactive(["feedback"]); }
        else if (reloadTab === "admin-users") { clearInactive(["users", "phoneSubscriptions", "verifications", "applications", "whitelist", "blacklist"]); state.drafts.userRoles = {}; state.drafts.userPlan = {}; state.drafts.userRole = {}; state.drafts.scopedPhone = {}; state.drafts.phoneSubNote = ""; state.drafts.wlLabel = ""; state.drafts.blReason = ""; }
        else if (reloadTab === "admin-system") { clearInactive(["ops", "scheduler", "snapshots", "outbox"]); }
        else if (reloadTab === "admin-ai") { clearInactive(["aiAnalytics"]); }
        else if (reloadTab === "admin-notifications") { clearInactive(["notifications"]); }
        if (reloadTab !== "admin-overview") state.data.overview = null;
        loadTabData(reloadTab, true);
        if (reloadTab !== "admin-overview") fetchKey("overview", () => apiAdmin().overview(), true);
      }
    } catch (e) {
      toast(errText(e), { tone: "bad" });
    }
  }

  function findUserQuotaSource(id, fallbackName) {
    const usersList = state.data.users && Array.isArray(state.data.users.users) ? state.data.users.users : [];
    const curUser = usersList.find((u) => String(u.id) === String(id)) || null;
    const aiList = (state.data.aiAnalytics && Array.isArray(state.data.aiAnalytics.userAnalytics))
      ? state.data.aiAnalytics.userAnalytics
      : [];
    const aiRow = aiList.find(
      (u) => (u.userId != null && String(u.userId) === String(id)) || String(u.ownerId || "") === ("user-" + String(id))
    ) || null;
    const sub = (curUser && curUser.subscription && typeof curUser.subscription === "object") ? curUser.subscription : {};
    const q = (curUser && curUser.aiQuota) || (aiRow && aiRow.quota) || null;
    const name = (curUser && (curUser.displayName || curUser.username))
      || (aiRow && aiRow.displayName)
      || fallbackName
      || "";
    const planId = String(sub.planId || (aiRow && aiRow.planId) || "free").toLowerCase();
    const planName = String(sub.planName || (aiRow && aiRow.planName) || "Бесплатный");
    return { name, planId, planName, quota: q };
  }

  function applyUserAiQuotaMutation(uid, payload, fromTab, okMsg) {
    const reloadTab = fromTab === "admin-ai" ? "admin-ai" : "admin-users";
    return runAction(
      async () => {
        const res = await apiAdmin().setUserAiQuota(uid, payload);
        if (reloadTab === "admin-ai") state.data.users = null;
        else state.data.aiAnalytics = null;
        return res;
      },
      reloadTab,
      okMsg
    );
  }

  function registerActions(ACTIONS) {
    if (!ACTIONS) return;
    if (EGE._adminAi && typeof EGE._adminAi.registerActions === "function") {
      EGE._adminAi.registerActions(ACTIONS, state, { loadTabData, scheduleRender, apiAdmin, runAction, toast, errText });
    }
    if (EGE._adminNotifications && typeof EGE._adminNotifications.registerActions === "function") {
      EGE._adminNotifications.registerActions(ACTIONS, state, { loadTabData, scheduleRender, apiAdmin, runAction, toast, errText });
    }
    ACTIONS["admin-auth-logout"] = () => { logout(); };
    ACTIONS["adm-auth-back"] = () => {
      stopBotPoll();
      state.auth.step = "phone";
      state.auth.error = "";
      state.auth.code = "";
      scheduleRender();
    };
    ACTIONS["adm-auth-resend"] = () => { submitPhoneStart(true); };
    ACTIONS["adm-auth-check-bot"] = () => {
      if (state.auth.botAuthToken) checkBotSessionStatus(state.auth.botAuthToken);
    };
    ACTIONS["adm-refresh"] = async (el) => {
      const tab = (el && el.dataset && el.dataset.v) || "admin-overview";
      if (isTabLoading(tab)) return;
      await loadTabData(tab, true);
      const hasErr = activeKeysForTab(tab).some((k) => Boolean(state.errors[k]));
      if (!hasErr) toast("Данные обновлены");
    };
    ACTIONS["adm-subtab"] = (el) => {
      const tab = el && el.dataset && el.dataset.tab;
      const val = el && el.dataset && el.dataset.v;
      if (!tab || !val) return;
      state.subTabs[tab] = val;
      loadTabData(tab, false);
      scheduleRender();
    };
    ACTIONS["adm-filter"] = (el) => {
      const key = el && el.dataset && el.dataset.key;
      const val = el && el.dataset && el.dataset.v;
      if (!key) return;
      state.filters[key] = val || "all";
      if (key === "verStatus" || key === "appStatus") loadTabData("admin-users", true);
      else if (key === "paymentStatus" || key === "refundStatus") loadTabData("admin-finance", true);
      else if (key === "fbKind" || key === "fbStatus") loadTabData("admin-feedback", true);
      else scheduleRender();
    };
    ACTIONS["adm-modal-close"] = () => {
      state.modal = null;
      renderModal();
    };
    ACTIONS["adm-preview-file"] = (el) => {
      state.modal = {
        kind: "file-preview",
        url: (el && el.dataset && el.dataset.url) || "",
        title: (el && el.dataset && el.dataset.title) || "Вложение",
        fileKind: (el && el.dataset && el.dataset.kind) || "pdf"
      };
      renderModal();
    };
    ACTIONS["adm-dispute-modal"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const action = el && el.dataset && el.dataset.v;
      state.modal = {
        kind: "action-note",
        op: "dispute",
        id,
        action,
        tone: action === "refund" ? "confirm" : "",
        title: action === "refund" ? `Одобрить возврат 100% по спору ${id}` : `Отклонить спор ${id}`,
        submitLabel: action === "refund" ? "Одобрить возврат" : "Отклонить"
      };
      renderModal();
    };
    ACTIONS["adm-req-apply"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const st = state.drafts.requestStatus[id] || "pending";
      runAction(() => apiAdmin().setRequestStatus(id, st), "admin-disputes", "Статус заявки обновлён");
    };
    ACTIONS["adm-tutor-mod"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const field = el && el.dataset && el.dataset.field;
      const val = (el && el.dataset && el.dataset.v) === "1";
      const payload = field === "bumped" ? { bumped: val } : { verified: val };
      runAction(() => apiAdmin().moderateTutor(id, payload), "admin-tutors", "Карточка репетитора обновлена");
    };
    ACTIONS["adm-tutor-tariff"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const tf = state.drafts.tutorTariff[id] || "free";
      runAction(() => apiAdmin().moderateTutor(id, { tariffId: tf }), "admin-tutors", "Тариф обновлён");
    };
    ACTIONS["adm-ver-modal"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const action = el && el.dataset && el.dataset.v;
      state.modal = {
        kind: "action-note",
        op: "verification",
        id,
        action,
        tone: action === "approve" ? "confirm" : "",
        title: action === "approve" ? `Одобрить документ ${id}` : `Отклонить документ ${id}`,
        submitLabel: action === "approve" ? "Одобрить" : "Отклонить"
      };
      renderModal();
    };
    ACTIONS["adm-app-modal"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const mode = el && el.dataset && el.dataset.v;
      const status = mode === "approve_publish" ? "approved" : mode;
      const publish = mode === "approve_publish";
      state.modal = {
        kind: "action-note",
        op: "application",
        id,
        action: status,
        publish,
        tone: status === "approved" ? "confirm" : "",
        title: publish ? `Одобрить заявку ${id} и опубликовать в каталог` : `Обновить заявку ${id} (${status})`,
        submitLabel: status === "approved" ? "Одобрить" : "Отклонить"
      };
      renderModal();
    };
    ACTIONS["adm-payout-dispatch-modal"] = (el) => {
      state.modal = { kind: "payout-dispatch", id: el && el.dataset && el.dataset.id };
      renderModal();
    };
    ACTIONS["adm-payout-sync"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      runAction(() => apiAdmin().syncPayout(id), "admin-finance", "Статус выплаты сверен");
    };
    ACTIONS["adm-payout-npd-modal"] = (el) => {
      state.modal = { kind: "npd-register", id: el && el.dataset && el.dataset.id };
      renderModal();
    };
    ACTIONS["adm-payout-npd-cancel"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      state.modal = {
        kind: "action-note",
        op: "npd-cancel",
        id,
        title: `Аннулировать чек НПД по выплате ${id}`,
        submitLabel: "Аннулировать чек"
      };
      renderModal();
    };
    ACTIONS["adm-payout-status-apply"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const st = state.drafts.payoutStatus[id] || "processing";
      runAction(() => apiAdmin().setPayoutStatus(id, st), "admin-finance", "Статус выплаты обновлён");
    };
    ACTIONS["adm-pay-sync"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      runAction(() => apiAdmin().syncPayment(id), "admin-finance", "Статус платежа сверен");
    };
    ACTIONS["adm-pay-refund-modal"] = (el) => {
      state.modal = {
        kind: "direct-refund",
        id: el && el.dataset && el.dataset.id,
        amount: el && el.dataset && el.dataset.amount
      };
      renderModal();
    };
    ACTIONS["adm-ref-dispatch"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      runAction(() => apiAdmin().dispatchRefund(id, ""), "admin-finance", "Возврат отправлен в шлюз");
    };
    ACTIONS["adm-ref-sync"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      runAction(() => apiAdmin().syncRefund(id), "admin-finance", "Статус возврата сверен");
    };
    ACTIONS["adm-ref-reject-modal"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      state.modal = {
        kind: "action-note",
        op: "refund-reject",
        id,
        title: `Отклонить возврат ${id}`,
        submitLabel: "Отклонить возврат"
      };
      renderModal();
    };
    ACTIONS["adm-fb-modal"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const st = el && el.dataset && el.dataset.v;
      state.modal = {
        kind: "action-note",
        op: "feedback",
        id,
        action: st,
        tone: st === "resolved" ? "confirm" : "",
        title: `Обновить обращение ${id} (${st})`,
        submitLabel: "Сохранить"
      };
      renderModal();
    };
    ACTIONS["adm-users-filters-toggle"] = () => {
      state.usersFiltersOpen = !state.usersFiltersOpen;
      scheduleRender();
    };
    ACTIONS["adm-users-filters-reset"] = () => {
      state.filters.userRole = "all";
      state.filters.userPlan = "all";
      state.filters.userLink = "all";
      state.filters.searchQ = "";
      scheduleRender();
    };
    ACTIONS["adm-user-role-toggle"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const roleVal = String((el && el.dataset && el.dataset.role) || "").trim().toLowerCase();
      if (!id || !roleVal) return;
      const list = state.data.users && Array.isArray(state.data.users.users) ? state.data.users.users : [];
      const curUser = list.find((u) => String(u.id) === String(id));
      const baseRoles = Array.isArray(state.drafts.userRoles[id]) && state.drafts.userRoles[id].length
        ? state.drafts.userRoles[id].slice()
        : ((curUser && Array.isArray(curUser.roles) && curUser.roles.length)
          ? curUser.roles.slice()
          : [String((curUser && curUser.role) || "student")]);
      const selfId = state.user && state.user.id != null ? String(state.user.id) : "";
      if (selfId && String(id) === selfId && roleVal === "admin" && baseRoles.includes("admin")) {
        toast("Нельзя снять роль admin с собственного аккаунта.", { tone: "bad" });
        return;
      }
      const idx = baseRoles.indexOf(roleVal);
      if (idx >= 0) {
        if (baseRoles.length <= 1) {
          toast("У пользователя должна остаться хотя бы одна роль.", { tone: "bad" });
          return;
        }
        baseRoles.splice(idx, 1);
      } else {
        baseRoles.push(roleVal);
      }
      state.drafts.userRoles[id] = baseRoles;
      scheduleRender();
    };
    ACTIONS["adm-user-role-apply"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const list = state.data.users && Array.isArray(state.data.users.users) ? state.data.users.users : [];
      const curUser = list.find((u) => String(u.id) === String(id));
      const roles = (Array.isArray(state.drafts.userRoles[id]) && state.drafts.userRoles[id].length)
        ? state.drafts.userRoles[id]
        : ((curUser && Array.isArray(curUser.roles) && curUser.roles.length)
          ? curUser.roles
          : [state.drafts.userRole[id] || (curUser && curUser.role) || "student"]);
      runAction(() => apiAdmin().setUserRole(id, roles), "admin-users", "Роли пользователя обновлены");
    };
    ACTIONS["adm-user-plan-apply"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const list = state.data.users && Array.isArray(state.data.users.users) ? state.data.users.users : [];
      const curUser = list.find((u) => String(u.id) === String(id));
      const curPlan = String((curUser && curUser.subscription && curUser.subscription.planId) || "free").toLowerCase();
      const nextPlan = state.drafts.userPlan[id] || curPlan;
      runAction(
        () => apiAdmin().setUserSubscription(id, { planId: nextPlan }),
        "admin-users",
        (res) => {
          const exp = fmtShortDate(res && res.subscription && res.subscription.expiresAt);
          return exp ? `Тариф обновлён (до ${exp})` : "Тариф пользователя обновлён";
        }
      );
    };
    ACTIONS["adm-user-plan-extend"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const list = state.data.users && Array.isArray(state.data.users.users) ? state.data.users.users : [];
      const curUser = list.find((u) => String(u.id) === String(id));
      const curPlan = String((curUser && curUser.subscription && curUser.subscription.planId) || "free").toLowerCase();
      const targetPlan = state.drafts.userPlan[id] || curPlan;
      if (targetPlan === "free") {
        toast("Сначала выберите платный тариф в списке", { tone: "bad" });
        return;
      }
      runAction(
        () => apiAdmin().setUserSubscription(id, { planId: targetPlan, durationDays: 30, extend: true }),
        "admin-users",
        (res) => {
          const sub = res && res.subscription;
          const exp = fmtShortDate(sub && sub.expiresAt);
          const pName = (sub && sub.planName) || targetPlan;
          return exp ? `Подписка «${pName}» продлена на месяц (до ${exp})` : `Подписка «${pName}» продлена на месяц`;
        }
      );
    };
    ACTIONS["adm-user-balance-open"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      state.modal = {
        kind: "user-balance",
        id,
        name: (el && el.dataset && el.dataset.name) || "",
        balance: Number((el && el.dataset && el.dataset.balance) || 0)
      };
      renderModal();
    };
    ACTIONS["adm-user-quota-open"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      const fallbackName = (el && el.dataset && el.dataset.name) || "";
      const fromTab = (el && el.dataset && el.dataset.fromTab) || "admin-users";
      const src = findUserQuotaSource(id, fallbackName);
      const q = src.quota || {};
      const lim5 = Number(q.limit5hRub) || 0;
      const lim7 = Number(q.limit7dRub) || 0;
      const used5 = Number(q.used5hRub) || 0;
      const used7 = Number(q.used7dRub) || 0;
      state.modal = {
        kind: "user-ai-quota",
        id: String(id),
        name: src.name,
        planId: src.planId,
        planName: src.planName,
        fromTab,
        has5hLimit: q.has5hLimit !== undefined ? Boolean(q.has5hLimit) : true,
        limit5hRub: lim5,
        limit7dRub: lim7,
        remaining5hRub: q.remaining5hRub != null ? Number(q.remaining5hRub) : Math.max(0, lim5 - used5),
        remaining7dRub: q.remaining7dRub != null ? Number(q.remaining7dRub) : Math.max(0, lim7 - used7),
        used5hRub: used5,
        used7dRub: used7,
        remaining5hPct: q.remaining5hPct != null ? Number(q.remaining5hPct) : 100,
        remaining7dPct: q.remaining7dPct != null ? Number(q.remaining7dPct) : 100,
        resetIn5hSec: Number(q.resetIn5hSec || 0),
        resetIn7dSec: Number(q.resetIn7dSec || 0),
        defaultHas5hLimit: q.defaultHas5hLimit !== undefined ? Boolean(q.defaultHas5hLimit) : Boolean(q.has5hLimit),
        defaultLimit5hRub: q.defaultLimit5hRub != null ? Number(q.defaultLimit5hRub) : lim5,
        defaultLimit7dRub: q.defaultLimit7dRub != null ? Number(q.defaultLimit7dRub) : lim7,
        isCustomQuota: Boolean(q.isCustomQuota),
        quotaResetAt: String(q.quotaResetAt || ""),
        grantAmount: "",
        grantWindow: "7d",
        grantResetUsage: true,
        syncRatio: true
      };
      renderModal();
    };
    ACTIONS["adm-user-quota-reset-quick"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      const fromTab = (el && el.dataset && el.dataset.fromTab) || "admin-users";
      applyUserAiQuotaMutation(
        id,
        { resetUsageNow: true },
        fromTab,
        "Лимиты 5ч и 7д сброшены — доступно 100%, таймеры обнулены"
      );
    };
    ACTIONS["adm-user-quota-grant-preset"] = (el) => {
      const m = state.modal;
      if (!m || m.kind !== "user-ai-quota") return;
      m.grantWindow = (el && el.dataset && el.dataset.win) || "7d";
      m.grantAmount = (el && el.dataset && el.dataset.amt) || "";
      renderModal();
    };
    ACTIONS["adm-user-quota-grant-apply"] = (el) => {
      const m = state.modal;
      const id = (el && el.dataset && el.dataset.id) || (m && m.id);
      if (!id || !m || m.kind !== "user-ai-quota") return;
      const preview = computeQuotaGrantPreview(m);
      if (!preview || !preview.valid) {
        toast("Укажите положительную сумму дополнительного лимита.", { tone: "bad" });
        return;
      }
      const amtNum = Number(String(m.grantAmount || "").trim().replace(",", "."));
      const win = String(m.grantWindow || "7d").toLowerCase();
      const resetUsageNow = m.grantResetUsage !== false;
      const fromTab = m.fromTab || "admin-users";
      state.modal = null;
      renderModal();
      applyUserAiQuotaMutation(
        id,
        { addBudgetRub: amtNum, addBudgetWindow: win, resetUsageNow },
        fromTab,
        (res) => {
          const g = (res && res.granted) || {};
          const d5 = Number(g.delta5hRub != null ? g.delta5hRub : preview.delta5);
          const d7 = Number(g.delta7dRub != null ? g.delta7dRub : preview.delta7);
          const parts = [];
          if (d5 > 0) parts.push(`5ч +${fmtQuotaRubVal(d5)} ₽`);
          if (d7 > 0) parts.push(`7д +${fmtQuotaRubVal(d7)} ₽`);
          return `Выдан доп. лимит (${parts.join(" · ")})${resetUsageNow ? ", расход сброшен" : ""}`;
        }
      );
    };
    ACTIONS["adm-user-quota-reset-usage"] = (el) => {
      const m = state.modal;
      const id = (el && el.dataset && el.dataset.id) || (m && m.id);
      if (!id) return;
      const fromTab = (m && m.fromTab) || "admin-users";
      state.modal = null;
      renderModal();
      applyUserAiQuotaMutation(
        id,
        { resetUsageNow: true },
        fromTab,
        "Расход по окнам 5ч и 7д сброшен — доступно 100% лимита"
      );
    };
    ACTIONS["adm-user-quota-clear"] = (el) => {
      const m = state.modal;
      const id = (el && el.dataset && el.dataset.id) || (m && m.id);
      if (!id) return;
      const fromTab = (m && m.fromTab) || "admin-users";
      state.modal = null;
      renderModal();
      applyUserAiQuotaMutation(
        id,
        { clearOverride: true },
        fromTab,
        "Лимиты ИИ возвращены к настройкам тарифа"
      );
    };
    ACTIONS["adm-user-verify-toggle"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const verified = (el && el.dataset && el.dataset.v) === "1";
      if (!id) return;
      runAction(
        () => apiAdmin().moderateUser(id, { verified }),
        "admin-users",
        verified ? "Галочка верификации выдана" : "Галочка верификации снята"
      );
    };
    ACTIONS["adm-user-top-open"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      const until = String((el && el.dataset && el.dataset.until) || "").trim();
      const existingYmd = until.length >= 10 ? until.slice(0, 10) : "";
      state.modal = {
        kind: "user-top",
        id,
        name: (el && el.dataset && el.dataset.name) || "",
        until,
        untilDate: existingYmd || addDaysYmd(7),
        presetDays: existingYmd ? 0 : 7
      };
      renderModal();
    };
    ACTIONS["adm-user-top-preset"] = (el) => {
      if (!state.modal || state.modal.kind !== "user-top") return;
      const days = Number((el && el.dataset && el.dataset.days) || 7);
      if (!Number.isFinite(days) || days < 1) return;
      state.modal.presetDays = days;
      state.modal.untilDate = addDaysYmd(days);
      renderModal();
    };
    ACTIONS["adm-user-top-clear"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      if ((el && el.dataset && el.dataset.close) === "1" || (state.modal && state.modal.kind === "user-top")) {
        state.modal = null;
        renderModal();
      }
      runAction(
        () => apiAdmin().moderateUser(id, { bumped: false }),
        "admin-users",
        "Пользователь убран из топа"
      );
    };
    ACTIONS["adm-user-delete-open"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const name = el && el.dataset && el.dataset.name;
      if (!id) return;
      state.modal = { kind: "user-delete", id, name: name || "" };
      renderModal();
    };
    ACTIONS["adm-user-blacklist-open"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      const name = el && el.dataset && el.dataset.name;
      const phone = el && el.dataset && el.dataset.phone;
      if (!id) return;
      state.modal = { kind: "user-blacklist", id, name: name || "", phone: phone || "" };
      renderModal();
    };
    ACTIONS["adm-whitelist-remove"] = (el) => {
      const digits = el && el.dataset && el.dataset.id;
      if (!digits) return;
      runAction(() => apiAdmin().removeWhitelist(digits), "admin-users", "Номер удалён из белого списка");
    };
    ACTIONS["adm-phone-sub-toggle"] = () => {
      state.phoneSubCollapsed = !state.phoneSubCollapsed;
      scheduleRender();
    };
    ACTIONS["adm-phone-sub-extend"] = (el) => {
      const digits = el && el.dataset && el.dataset.id;
      const planId = (el && el.dataset && el.dataset.plan) || "pro";
      if (!digits) return;
      runAction(
        () => apiAdmin().addPhoneSubscription({ phone: digits, country: "RU", planId, durationDays: 30, extend: true }),
        "admin-users",
        (res) => {
          const d = res && res.item && res.item.durationDays;
          return d ? `Срок ожидания увеличен (итого ${d} дн. при регистрации)` : "Срок ожидания продлён на 30 дней";
        }
      );
    };
    ACTIONS["adm-phone-sub-remove"] = (el) => {
      const digits = el && el.dataset && el.dataset.id;
      if (!digits) return;
      runAction(() => apiAdmin().removePhoneSubscription(digits), "admin-users", "Предвыданная подписка удалена");
    };
    ACTIONS["adm-blacklist-remove"] = (el) => {
      const id = el && el.dataset && el.dataset.id;
      if (!id) return;
      runAction(() => apiAdmin().removeBlacklist(id), "admin-users", "Удалено из чёрного списка");
    };
    ACTIONS["adm-run-scheduler"] = () => {
      runAction(() => apiAdmin().runScheduler(), "admin-system", "Планировщик выполнен");
    };
    ACTIONS["adm-run-backup"] = () => {
      runAction(() => apiAdmin().runBackup(), "admin-system", "Резервная копия создана");
    };
    ACTIONS["adm-test-alert"] = () => {
      runAction(() => apiAdmin().sendTestAlert(), null, "Тестовый алерт отправлен в Telegram");
    };
  }

  function registerForms(FORMS) {
    if (!FORMS) return;
    if (EGE._adminAi && typeof EGE._adminAi.registerForms === "function") {
      EGE._adminAi.registerForms(FORMS, state, { loadTabData, scheduleRender, apiAdmin, runAction, toast, errText });
    }
    if (EGE._adminNotifications && typeof EGE._adminNotifications.registerForms === "function") {
      EGE._adminNotifications.registerForms(FORMS, state, { loadTabData, scheduleRender, apiAdmin, runAction, toast, errText });
    }
    FORMS["adm-auth-start"] = () => { submitPhoneStart(false); };
    FORMS["adm-auth-verify"] = () => { submitCodeVerify(); };
    FORMS["adm-whitelist-add"] = (form) => {
      const ph = readScopedPhoneSubmit(form, "adm-wl-phone");
      if (!ph) return;
      const lEl = form && form.querySelector ? form.querySelector("[name='label']") : null;
      const label = lEl ? String(lEl.value || "").trim() : "";
      runAction(() => apiAdmin().addWhitelist({ phone: ph.phone, country: ph.country, label }), "admin-users", "Номер добавлен в белый список");
    };
    FORMS["adm-phone-sub-add"] = (form) => {
      const ph = readScopedPhoneSubmit(form, "adm-phone-sub");
      if (!ph) return;
      const sEl = form && form.querySelector ? form.querySelector("[name='planId']") : null;
      const nEl = form && form.querySelector ? form.querySelector("[name='note']") : null;
      const planId = sEl ? String(sEl.value || "pro").trim().toLowerCase() : "pro";
      const note = nEl ? String(nEl.value || "").trim() : "";
      runAction(
        () => apiAdmin().addPhoneSubscription({ phone: ph.phone, country: ph.country, planId, durationDays: 30, note }),
        "admin-users",
        (res) => {
          if (res && res.appliedImmediately) {
            const sub = res.subscription || {};
            const exp = fmtShortDate(sub.expiresAt);
            const pName = sub.planName || planId;
            return exp
              ? `Аккаунт уже зарегистрирован — подписка «${pName}» применена (до ${exp})`
              : `Аккаунт уже зарегистрирован — подписка «${pName}» применена`;
          }
          const it = (res && res.item) || {};
          const pName = it.planName || planId;
          return `Подписка «${pName}» (30 дн.) назначена на ${it.phone || ph.phone} и активируется при регистрации`;
        }
      );
    };
    FORMS["adm-blacklist-add"] = (form) => {
      const ph = readScopedPhoneSubmit(form, "adm-bl-phone");
      if (!ph) return;
      const rEl = form && form.querySelector ? form.querySelector("[name='reason']") : null;
      const reason = rEl ? String(rEl.value || "").trim() : "";
      runAction(() => apiAdmin().addBlacklist({ phone: ph.phone, country: ph.country, reason }), "admin-users", "Добавлено в чёрный список");
    };
    FORMS["adm-user-delete-confirm"] = () => {
      const m = state.modal;
      if (!m || !m.id) return;
      const uid = m.id;
      state.modal = null;
      renderModal();
      runAction(() => apiAdmin().deleteUser(uid), "admin-users", "Пользователь удалён");
    };
    FORMS["adm-user-blacklist-confirm"] = (form) => {
      const m = state.modal;
      if (!m || !m.id) return;
      const rEl = form && form.querySelector ? form.querySelector("[name='reason']") : null;
      const reason = rEl ? String(rEl.value || "").trim() : "";
      const uid = Number(m.id);
      const name = m.name || "";
      state.modal = null;
      renderModal();
      runAction(() => apiAdmin().addBlacklist({ userId: uid, displayName: name, reason }), "admin-users", "Пользователь добавлен в чёрный список");
    };
    FORMS["adm-user-balance-submit"] = (form) => {
      const m = state.modal;
      if (!m || !m.id) return;
      const opEl = form && form.querySelector ? form.querySelector("[name='op']") : null;
      const amtEl = form && form.querySelector ? form.querySelector("[name='amount']") : null;
      const reasonEl = form && form.querySelector ? form.querySelector("[name='reason']") : null;
      const rawAmt = Math.round(Number(amtEl && amtEl.value) || 0);
      if (!Number.isFinite(rawAmt) || rawAmt <= 0) {
        toast("Укажите положительную сумму в рублях.", { tone: "bad" });
        return;
      }
      const isDebit = opEl && String(opEl.value || "") === "debit";
      const deltaRub = isDebit ? -rawAmt : rawAmt;
      const reason = reasonEl ? String(reasonEl.value || "").trim() : "";
      const uid = m.id;
      state.modal = null;
      renderModal();
      runAction(
        () => apiAdmin().adjustUserBalance(uid, { deltaRub, reason }),
        "admin-users",
        isDebit ? "Средства списаны с баланса" : "Баланс пользователя пополнен"
      );
    };
    FORMS["adm-user-ai-quota-submit"] = (form) => {
      const m = state.modal;
      if (!m || !m.id) return;
      const h5El = form && form.querySelector ? form.querySelector("[name='has5hLimit']") : null;
      const l5El = form && form.querySelector ? form.querySelector("[name='limit5hRub']") : null;
      const l7El = form && form.querySelector ? form.querySelector("[name='limit7dRub']") : null;
      const has5hLimit = !!(h5El && h5El.checked);
      const parseLim = (inp, maxCap) => {
        const clean = String((inp && inp.value) || "0").trim().replace(",", ".");
        if (!clean) return 0;
        const v = Number(clean);
        return Number.isFinite(v) && v >= 0 && v <= maxCap ? Math.round(v * 100) / 100 : NaN;
      };
      const limit5hRub = parseLim(l5El, 1_000_000);
      const limit7dRub = parseLim(l7El, 10_000_000);
      if (!Number.isFinite(limit5hRub) || !Number.isFinite(limit7dRub)) {
        toast("Укажите корректные неотрицательные суммы бюджета в рублях.", { tone: "bad" });
        return;
      }
      const uid = m.id;
      const fromTab = m.fromTab || "admin-users";
      state.modal = null;
      renderModal();
      applyUserAiQuotaMutation(
        uid,
        { has5hLimit, limit5hRub, limit7dRub },
        fromTab,
        "Индивидуальные лимиты ИИ сохранены"
      );
    };
    FORMS["adm-user-top-submit"] = (form) => {
      const m = state.modal;
      if (!m || !m.id) return;
      const dtEl = form && form.querySelector ? form.querySelector("[name='untilDate']") : null;
      const untilDate = String((dtEl && dtEl.value) || m.untilDate || "").trim();
      if (!untilDate) {
        toast("Укажите дату, до которой пользователь будет в топе.", { tone: "bad" });
        return;
      }
      const uid = m.id;
      state.modal = null;
      renderModal();
      runAction(
        () => apiAdmin().moderateUser(uid, { bumped: true, bumpedUntil: untilDate }),
        "admin-users",
        (res) => {
          const dtStr = fmtShortDate((res && res.user && res.user.bumpedUntil) || untilDate);
          return dtStr ? `Пользователь поднят в топ до ${dtStr}` : "Пользователь поднят в топ";
        }
      );
    };
    FORMS["adm-note-action"] = (form) => {
      const m = state.modal;
      if (!m) return;
      const noteEl = form && form.querySelector ? form.querySelector("[name='note']") : null;
      const note = noteEl ? String(noteEl.value || "").trim() : "";
      state.modal = null;
      renderModal();
      if (m.op === "dispute") {
        runAction(() => apiAdmin().resolveDispute(m.id, { action: m.action, resolutionNote: note }), "admin-disputes", "Спор обработан");
      } else if (m.op === "verification") {
        runAction(() => apiAdmin().reviewVerification(m.id, { action: m.action, reviewNote: note }), "admin-users", "Проверка документа завершена");
      } else if (m.op === "application") {
        runAction(() => apiAdmin().reviewTutorApplication(m.id, { status: m.action, reviewNote: note, publishToCatalog: !!m.publish }), "admin-users", "Заявка обновлена");
      } else if (m.op === "feedback") {
        runAction(() => apiAdmin().reviewFeedback(m.id, { status: m.action, reviewNote: note }), "admin-feedback", "Тикет обновлён");
      } else if (m.op === "refund-reject") {
        runAction(() => apiAdmin().rejectRefund(m.id, note), "admin-finance", "Возврат отклонён");
      } else if (m.op === "npd-cancel") {
        runAction(() => apiAdmin().cancelPayoutNpd(m.id, note || "Чек сформирован ошибочно"), "admin-finance", "Чек НПД аннулирован");
      }
    };
    FORMS["adm-direct-refund"] = (form) => {
      const m = state.modal;
      if (!m) return;
      const amtEl = form && form.querySelector ? form.querySelector("[name='amount']") : null;
      const reasonEl = form && form.querySelector ? form.querySelector("[name='reason']") : null;
      const amount = amtEl && amtEl.value ? Math.round(Number(amtEl.value) || 0) : null;
      const reason = reasonEl ? String(reasonEl.value || "").trim() : "";
      state.modal = null;
      renderModal();
      runAction(() => apiAdmin().createPaymentRefund(m.id, { amount, reason }), "admin-finance", "Возврат создан");
    };
    FORMS["adm-payout-dispatch"] = (form) => {
      const m = state.modal;
      if (!m) return;
      const getVal = (n) => {
        const el = form && form.querySelector ? form.querySelector(`[name='${n}']`) : null;
        return el ? String(el.value || "").trim() : "";
      };
      state.modal = null;
      renderModal();
      runAction(
        () => apiAdmin().dispatchPayout(m.id, {
          sbpPhone: getVal("sbpPhone"),
          sbpBankId: getVal("sbpBankId"),
          cardNumber: getVal("cardNumber")
        }),
        "admin-finance",
        "Выплата отправлена"
      );
    };
    FORMS["adm-npd-register"] = (form) => {
      const m = state.modal;
      if (!m) return;
      const getVal = (n) => {
        const el = form && form.querySelector ? form.querySelector(`[name='${n}']`) : null;
        return el ? String(el.value || "").trim() : "";
      };
      state.modal = null;
      renderModal();
      runAction(
        () => apiAdmin().registerPayoutNpd(m.id, {
          tutorInn: getVal("tutorInn"),
          receiptUrl: getVal("receiptUrl")
        }),
        "admin-finance",
        "Чек НПД зарегистрирован"
      );
    };
  }

  function handleInput(el) {
    if (!el || !el.dataset) return false;
    const kind = el.dataset.admInput;
    if (!kind) return false;
    if (kind === "search") {
      state.filters.searchQ = String(el.value || "");
      scheduleRender();
      return true;
    }
    if (kind === "auth-code") {
      const clean = String(el.value || "").replace(/\D+/g, "").slice(0, 4);
      el.value = clean;
      state.auth.code = clean;
      state.auth.error = "";
      if (clean.length === 4 && !state.auth.busy) submitCodeVerify();
      return true;
    }
    if (kind === "user-top-date") {
      const val = String(el.value || "").trim();
      if (state.modal && state.modal.kind === "user-top") {
        state.modal.untilDate = val;
        state.modal.presetDays = 0;
      }
      const doc = typeof document !== "undefined" ? document : null;
      const tip = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-top-preview") : null;
      if (tip) {
        const pretty = fmtShortDate(val) || val || "—";
        tip.innerHTML = `Будет в топе до <b class="num" style="color:var(--ink)">${esc(pretty)}</b> (включительно).`;
      }
      return true;
    }
    if (kind === "phone-sub-note") {
      state.drafts.phoneSubNote = String(el.value || "");
      return true;
    }
    if (kind === "wl-label") {
      state.drafts.wlLabel = String(el.value || "");
      return true;
    }
    if (kind === "bl-reason") {
      state.drafts.blReason = String(el.value || "");
      return true;
    }
    if (kind === "user-quota-grant") {
      if (state.modal && state.modal.kind === "user-ai-quota") {
        state.modal.grantWindow = "7d";
        state.modal.grantAmount = String(el.value || "");
        const doc = typeof document !== "undefined" ? document : null;
        const box = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-uq-grant-preview") : null;
        if (box) box.innerHTML = renderQuotaGrantPreviewHTML(state.modal);
        const modalEl = el.closest ? el.closest(".modal-card") : null;
        if (modalEl && typeof modalEl.querySelectorAll === "function") {
          modalEl.querySelectorAll(".adm-quota-preset-btn").forEach((btn) => {
            const on = btn.dataset && btn.dataset.win === "7d" && String(btn.dataset.amt || "") === String(state.modal.grantAmount || "").trim();
            if (btn.classList) btn.classList.toggle("is-active", on);
          });
        }
      }
      return true;
    }
    if (kind === "user-quota-5h" || kind === "user-quota-7d") {
      if (state.modal && state.modal.kind === "user-ai-quota") {
        const clean = String(el.value || "").trim().replace(",", ".");
        const v = Number(clean);
        const ratio = computeQuotaGrantRatio(state.modal);
        const doc = typeof document !== "undefined" ? document : null;
        if (kind === "user-quota-5h") {
          state.modal.limit5hRub = Number.isFinite(v) && v >= 0 ? v : 0;
          if (state.modal.syncRatio !== false && state.modal.has5hLimit && Number.isFinite(v) && v >= 0 && clean !== "") {
            const next7 = Math.round(Math.min(10_000_000, v * ratio) * 100) / 100;
            state.modal.limit7dRub = next7;
            const el7 = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-uq-7d") : null;
            if (el7) el7.value = String(next7);
          }
        } else {
          state.modal.limit7dRub = Number.isFinite(v) && v >= 0 ? v : 0;
          if (state.modal.syncRatio !== false && state.modal.has5hLimit && Number.isFinite(v) && v >= 0 && clean !== "" && ratio > 0) {
            const next5 = Math.round(Math.min(1_000_000, v / ratio) * 100) / 100;
            state.modal.limit5hRub = next5;
            const el5 = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-uq-5h") : null;
            if (el5) el5.value = String(next5);
          }
        }
      }
      return true;
    }
    if (EGE._adminAi && typeof EGE._adminAi.handleInput === "function") {
      if (EGE._adminAi.handleInput(el, state, { scheduleRender })) return true;
    }
    if (EGE._adminNotifications && typeof EGE._adminNotifications.handleInput === "function") {
      if (EGE._adminNotifications.handleInput(el, state, { scheduleRender })) return true;
    }
    return false;
  }

  function handleChange(el) {
    if (!el || !el.dataset) return false;
    const kind = el.dataset.admChange;
    if (!kind) return false;
    if (kind === "phone-sub-plan") {
      state.drafts.phoneSubPlan = el.value || "pro";
      return true;
    }
    if (kind === "user-quota-has5h") {
      if (state.modal && state.modal.kind === "user-ai-quota") {
        state.modal.has5hLimit = !!el.checked;
      }
      return true;
    }
    if (kind === "user-quota-grant-reset") {
      if (state.modal && state.modal.kind === "user-ai-quota") {
        state.modal.grantResetUsage = !!el.checked;
        const doc = typeof document !== "undefined" ? document : null;
        const box = doc && typeof doc.getElementById === "function" ? doc.getElementById("adm-uq-grant-preview") : null;
        if (box) box.innerHTML = renderQuotaGrantPreviewHTML(state.modal);
      }
      return true;
    }
    if (kind === "user-quota-sync") {
      if (state.modal && state.modal.kind === "user-ai-quota") {
        state.modal.syncRatio = !!el.checked;
      }
      return true;
    }
    if (kind === "ai-model") {
      state.filters.aiModel = el.value || "all";
      state.filters.aiActiveBucket = -1;
      loadTabData("admin-ai", true);
      scheduleRender();
      return true;
    }
    if (EGE._adminAi && typeof EGE._adminAi.handleChange === "function") {
      if (EGE._adminAi.handleChange(el, state, { scheduleRender, apiAdmin, toast, errText, loadTabData })) return true;
    }
    if (EGE._adminNotifications && typeof EGE._adminNotifications.handleChange === "function") {
      if (EGE._adminNotifications.handleChange(el, state, { scheduleRender, apiAdmin, toast, errText, loadTabData })) return true;
    }
    const id = el.dataset.id;
    if (!id) return false;
    if (kind === "req-status") { state.drafts.requestStatus[id] = el.value; return true; }
    if (kind === "tutor-tariff") { state.drafts.tutorTariff[id] = el.value; return true; }
    if (kind === "payout-status") { state.drafts.payoutStatus[id] = el.value; return true; }
    if (kind === "user-role") { state.drafts.userRole[id] = el.value; return true; }
    if (kind === "user-plan") {
      state.drafts.userPlan[id] = el.value;
      scheduleRender();
      return true;
    }
    return false;
  }

  views.admin = {
    configure(ctx) {
      _ctx = Object.assign({}, _ctx, ctx || {});
    },
    init,
    logout,
    isReady() { return !!state.ready; },
    isAuthenticated() { return !!state.authenticated; },
    setPhoneDraft,
    setScopedPhoneDraft,
    renderAuthScreen,
    view,
    modalHTML,
    dismissModal,
    badgeCounts,
    loadActiveTab(tabId, force) {
      loadTabData(tabId || "admin-overview", !!force);
    },
    registerActions,
    registerForms,
    handleInput,
    handleChange,
    _state: state
  };
})();
