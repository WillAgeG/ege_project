"""Хранилище настраиваемых правил авто-напоминаний и ручных рассылок уведомлений."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid


DEFAULT_NOTIFICATION_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "sub_expiry_24h_tg",
        "name": "Оплата подписки · за 1 день (Telegram)",
        "description": "Автоматически отправляется в Telegram, когда до окончания платного тарифа остаётся ≤ 24 ч.",
        "channel": "telegram",
        "reminderKind": "24h",
        "enabled": True,
        "leadHours": 24.0,
        "leadEditable": True,
        "titleTemplate": "⏰ Осталось меньше суток до окончания подписки «Вектор ИИ · {plan}»",
        "bodyTemplate": (
            "Действует до: {expiresAt}\n"
            "Продлите подписку ({price}/мес), чтобы сохранить доступ ко всем ИИ-моделям без перерыва."
        ),
        "buttonText": "🔄 Продлить «{plan}»",
        "buttonUrl": "{renewUrl}",
        "placeholders": ["{plan}", "{price}", "{expiresAt}", "{renewUrl}"],
    },
    {
        "id": "sub_expiry_24h_site",
        "name": "Оплата подписки · за 1 день (На сайте)",
        "description": "Уведомление на сайте (тост и колокольчик) при входе за 1 день до конца подписки.",
        "channel": "site",
        "reminderKind": "24h_site",
        "enabled": True,
        "leadHours": 24.0,
        "leadEditable": True,
        "titleTemplate": "Пора продлить подписку",
        "bodyTemplate": (
            "Тариф «{plan}» действует до {expiresAt} (остался 1 день). "
            "Продлите подписку, чтобы сохранить доступ к моделям."
        ),
        "buttonText": "",
        "buttonUrl": "",
        "placeholders": ["{plan}", "{price}", "{expiresAt}"],
    },
    {
        "id": "sub_expiry_3d_tg",
        "name": "Оплата подписки · за 3 дня (Telegram)",
        "description": "Заблаговременное напоминание в Telegram за 3 дня (72 ч) до окончания подписки.",
        "channel": "telegram",
        "reminderKind": "3d",
        "enabled": True,
        "leadHours": 72.0,
        "leadEditable": True,
        "titleTemplate": "⏳ Подписка «Вектор ИИ · {plan}» истекает через 3 дня",
        "bodyTemplate": (
            "Действует до: {expiresAt}\n"
            "Продлите заранее ({price}/мес) — новые 30 дней добавятся к текущему сроку без потери оставшихся дней."
        ),
        "buttonText": "🔄 Продлить «{plan}»",
        "buttonUrl": "{renewUrl}",
        "placeholders": ["{plan}", "{price}", "{expiresAt}", "{renewUrl}"],
    },
    {
        "id": "sub_expired_tg",
        "name": "Подписка закончилась (Telegram)",
        "description": "Напоминание в Telegram в течение первых 24 ч после истечения оплаченного периода.",
        "channel": "telegram",
        "reminderKind": "expired",
        "enabled": True,
        "leadHours": 0.0,
        "leadEditable": False,
        "titleTemplate": "🔔 Срок подписки «Вектор ИИ · {plan}» закончился",
        "bodyTemplate": (
            "Доступ переведён на тариф «Бесплатный» (GigaChat 3).\n"
            "Продлите «{plan}» ({price}/мес) в 1 клик, чтобы сразу вернуть все модели и квоты."
        ),
        "buttonText": "🔄 Продлить «{plan}»",
        "buttonUrl": "{renewUrl}",
        "placeholders": ["{plan}", "{price}", "{expiresAt}", "{renewUrl}"],
    },
)

DEFAULT_NOTIFICATION_RULES_MAP: dict[str, dict[str, Any]] = {
    str(r["id"]): dict(r) for r in DEFAULT_NOTIFICATION_RULES
}


def render_notification_template(text: Any, variables: dict[str, Any] | None = None) -> str:
    """Безопасно подставляет плейсхолдеры вида {plan}, не падая на произвольных фигурных скобках."""
    out = str(text or "")
    for key, val in (variables or {}).items():
        token = "{" + str(key).strip("{}") + "}"
        out = out.replace(token, str(val if val is not None else ""))
    return out


class _StoreNotificationsMixin:
    """Миксин настроек правил авто-уведомлений, ручных рассылок и истории отправок."""

    @staticmethod
    def _merge_rule_row(base: dict[str, Any], row: dict[str, Any] | None) -> dict[str, Any]:
        merged = dict(base)
        merged["placeholders"] = list(base.get("placeholders") or ())
        if row is None:
            merged["customized"] = False
            merged["updatedBy"] = None
            merged["updatedAt"] = None
            return merged
        merged["enabled"] = bool(int(row.get("enabled", 1)))
        if base.get("leadEditable", True) and row.get("lead_hours") is not None:
            merged["leadHours"] = round(float(row["lead_hours"]), 2)
        else:
            merged["leadHours"] = float(base.get("leadHours") or 0.0)
        title_tpl = str(row.get("title_template") or "")
        body_tpl = str(row.get("body_template") or "")
        if title_tpl:
            merged["titleTemplate"] = title_tpl
        if body_tpl:
            merged["bodyTemplate"] = body_tpl
        if row.get("button_text") is not None:
            merged["buttonText"] = str(row["button_text"] or "")
        if row.get("button_url") is not None:
            merged["buttonUrl"] = str(row["button_url"] or "")
        merged["customized"] = True
        merged["updatedBy"] = str(row.get("updated_by") or "") or None
        merged["updatedAt"] = str(row.get("updated_at") or "") or None
        return merged

    def list_notification_rules(self) -> list[dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT rule_id, enabled, lead_hours, title_template, body_template,
                       button_text, button_url, updated_by, updated_at
                FROM ta_notification_rules
                """
            ).fetchall()
        by_id = {str(r["rule_id"]): r for r in rows}
        return [self._merge_rule_row(base, by_id.get(str(base["id"]))) for base in DEFAULT_NOTIFICATION_RULES]

    def get_notification_rule(self, rule_id: str) -> dict[str, Any]:
        clean_id = str(rule_id or "").strip()
        base = DEFAULT_NOTIFICATION_RULES_MAP.get(clean_id)
        if base is None:
            raise ValueError(f"Неизвестное правило уведомлений: {rule_id}")
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT rule_id, enabled, lead_hours, title_template, body_template,
                       button_text, button_url, updated_by, updated_at
                FROM ta_notification_rules
                WHERE rule_id = %s
                """,
                (clean_id,),
            ).fetchone()
        return self._merge_rule_row(base, row)

    def upsert_notification_rule(
        self,
        rule_id: str,
        *,
        enabled: bool | None = None,
        lead_hours: float | None = None,
        title_template: str | None = None,
        body_template: str | None = None,
        button_text: str | None = None,
        button_url: str | None = None,
        updated_by: str = "admin",
    ) -> dict[str, Any]:
        clean_id = str(rule_id or "").strip()
        base = DEFAULT_NOTIFICATION_RULES_MAP.get(clean_id)
        if base is None:
            raise ValueError(f"Неизвестное правило уведомлений: {rule_id}")
        cur = self.get_notification_rule(clean_id)

        eff_enabled = bool(cur["enabled"]) if enabled is None else bool(enabled)
        if not base.get("leadEditable", True):
            eff_lead = 0.0
        elif lead_hours is None:
            eff_lead = float(cur["leadHours"])
        else:
            try:
                eff_lead = round(float(lead_hours), 2)
            except (TypeError, ValueError) as exc:
                raise ValueError("Некорректный срок напоминания в часах.") from exc
            if eff_lead < 1.0 or eff_lead > 336.0:
                raise ValueError("Срок напоминания должен быть от 1 до 336 часов.")

        eff_title = (
            str(title_template).strip() if title_template is not None else str(cur["titleTemplate"])
        )[:200]
        eff_body = (
            str(body_template).strip() if body_template is not None else str(cur["bodyTemplate"])
        )[:2000]
        if not eff_title:
            raise ValueError("Заголовок уведомления не может быть пустым.")
        if not eff_body:
            raise ValueError("Текст уведомления не может быть пустым.")

        if base.get("channel") == "site":
            eff_btn_text = ""
            eff_btn_url = ""
        else:
            eff_btn_text = (
                str(button_text).strip() if button_text is not None else str(cur.get("buttonText") or "")
            )[:64]
            eff_btn_url = (
                str(button_url).strip() if button_url is not None else str(cur.get("buttonUrl") or "")
            )[:500]

        now_iso = datetime.now(timezone.utc).isoformat()
        clean_actor = str(updated_by or "admin").strip()[:64] or "admin"
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_notification_rules (
                    rule_id, enabled, lead_hours, title_template, body_template,
                    button_text, button_url, updated_by, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (rule_id) DO UPDATE SET
                    enabled = EXCLUDED.enabled,
                    lead_hours = EXCLUDED.lead_hours,
                    title_template = EXCLUDED.title_template,
                    body_template = EXCLUDED.body_template,
                    button_text = EXCLUDED.button_text,
                    button_url = EXCLUDED.button_url,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    clean_id,
                    1 if eff_enabled else 0,
                    eff_lead,
                    eff_title,
                    eff_body,
                    eff_btn_text,
                    eff_btn_url,
                    clean_actor,
                    now_iso,
                ),
            )
        return self.get_notification_rule(clean_id)

    def reset_notification_rule(self, rule_id: str | None = None) -> list[dict[str, Any]]:
        clean = str(rule_id or "").strip()
        if clean and clean != "all":
            if clean not in DEFAULT_NOTIFICATION_RULES_MAP:
                raise ValueError(f"Неизвестное правило уведомлений: {rule_id}")
        with self.transaction() as conn:
            if not clean or clean == "all":
                conn.execute("DELETE FROM ta_notification_rules")
            else:
                conn.execute("DELETE FROM ta_notification_rules WHERE rule_id = %s", (clean,))
        return self.list_notification_rules()

    def record_notification_campaign(
        self,
        *,
        kind: str = "manual",
        channel: str = "telegram",
        audience: str = "self",
        title: str,
        body: str,
        button_text: str = "",
        button_url: str = "",
        recipients_total: int = 0,
        sent_count: int = 0,
        failed_count: int = 0,
        created_by: str = "admin",
    ) -> dict[str, Any]:
        cid = f"ntf-{uuid.uuid4().hex[:12]}"
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_kind = str(kind or "manual").strip()[:24] or "manual"
        clean_chan = str(channel or "telegram").strip().lower()[:16] or "telegram"
        if clean_chan not in {"telegram", "site", "both"}:
            clean_chan = "telegram"
        clean_aud = str(audience or "self").strip()[:48] or "self"
        clean_title = str(title or "").strip()[:200]
        clean_body = str(body or "").strip()[:2000]
        clean_btn_txt = str(button_text or "").strip()[:64]
        clean_btn_url = str(button_url or "").strip()[:500]
        clean_actor = str(created_by or "admin").strip()[:64] or "admin"
        tot = max(0, int(recipients_total or 0))
        ok_cnt = max(0, int(sent_count or 0))
        fail_cnt = max(0, int(failed_count or 0))

        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_notification_campaigns (
                    id, kind, channel, audience, title, body, button_text, button_url,
                    recipients_total, sent_count, failed_count, created_by, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    cid,
                    clean_kind,
                    clean_chan,
                    clean_aud,
                    clean_title,
                    clean_body,
                    clean_btn_txt,
                    clean_btn_url,
                    tot,
                    ok_cnt,
                    fail_cnt,
                    clean_actor,
                    now_iso,
                ),
            )
        return {
            "id": cid,
            "kind": clean_kind,
            "channel": clean_chan,
            "audience": clean_aud,
            "title": clean_title,
            "body": clean_body,
            "buttonText": clean_btn_txt,
            "buttonUrl": clean_btn_url,
            "recipientsTotal": tot,
            "sentCount": ok_cnt,
            "failedCount": fail_cnt,
            "createdBy": clean_actor,
            "createdAt": now_iso,
        }

    def list_notification_campaigns(self, *, limit: int = 50) -> list[dict[str, Any]]:
        eff_limit = max(1, min(200, int(limit or 50)))
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT id, kind, channel, audience, title, body, button_text, button_url,
                       recipients_total, sent_count, failed_count, created_by, created_at
                FROM ta_notification_campaigns
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (eff_limit,),
            ).fetchall()
        return [
            {
                "id": str(r["id"]),
                "kind": str(r["kind"] or "manual"),
                "channel": str(r["channel"] or "telegram"),
                "audience": str(r["audience"] or "self"),
                "title": str(r["title"] or ""),
                "body": str(r["body"] or ""),
                "buttonText": str(r["button_text"] or ""),
                "buttonUrl": str(r["button_url"] or ""),
                "recipientsTotal": int(r["recipients_total"] or 0),
                "sentCount": int(r["sent_count"] or 0),
                "failedCount": int(r["failed_count"] or 0),
                "createdBy": str(r["created_by"] or "admin"),
                "createdAt": str(r["created_at"] or ""),
            }
            for r in rows
        ]

    def list_recent_subscription_reminders(self, *, limit: int = 50) -> list[dict[str, Any]]:
        eff_limit = max(1, min(200, int(limit or 50)))
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT owner_id, expires_at, kind, channel, chat_id, plan_id, sent_at
                FROM ta_subscription_reminders_sent
                ORDER BY sent_at DESC
                LIMIT %s
                """,
                (eff_limit,),
            ).fetchall()
        return [
            {
                "ownerId": str(r["owner_id"]),
                "expiresAt": str(r["expires_at"] or ""),
                "kind": str(r["kind"] or ""),
                "channel": str(r["channel"] or "telegram"),
                "chatId": str(r["chat_id"] or ""),
                "planId": str(r["plan_id"] or ""),
                "sentAt": str(r["sent_at"] or ""),
            }
            for r in rows
        ]

    def summarize_notification_activity(self) -> dict[str, int]:
        cutoff_iso = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        with self.connection() as conn:
            r_auto = conn.execute(
                """
                SELECT
                    COUNT(*)::int AS total_cnt,
                    COUNT(*) FILTER (WHERE sent_at >= %s)::int AS recent_cnt
                FROM ta_subscription_reminders_sent
                """,
                (cutoff_iso,),
            ).fetchone()
            r_camp = conn.execute(
                "SELECT COUNT(*)::int AS cnt FROM ta_notification_campaigns"
            ).fetchone()
        return {
            "autoSent7d": int((r_auto or {}).get("recent_cnt") or 0),
            "autoSentTotal": int((r_auto or {}).get("total_cnt") or 0),
            "campaignsTotal": int((r_camp or {}).get("cnt") or 0),
        }
