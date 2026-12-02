#!/usr/bin/env python3
"""CLI-утилита для загрузки, сброса, очистки и настройки демонстрационного набора Teacher Agent (PostgreSQL)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.config import load_settings
from backend.teacher_agent import (
    TeacherAgentStore,
    load_teacher_agent_config,
)
from backend.teacher_agent.config import resolve_teacher_agent_database_url
from backend.teacher_agent.seed import (
    DEMO_OWNER_ID,
    seed_demo_stand,
    set_pdf_conflict,
    set_prompt_injection,
    set_schedule_outage,
)
from databases.postgres.store import create_store


def _resolve_owner_id(settings: Any, owner_id: str | None, username: str | None) -> str:
    if username and username.strip():
        clean_user = username.strip().lstrip("@").lower()
        db = create_store(settings)
        try:
            uid = db.find_user_id_by_username(clean_user)
        finally:
            db.close()
        if uid is None:
            raise SystemExit(f"Пользователь '{clean_user}' не найден в oltp.users.")
        return f"user-{int(uid)}"
    clean_owner = (owner_id or DEMO_OWNER_ID).strip()
    return clean_owner or DEMO_OWNER_ID


def _collect_status(store: TeacherAgentStore, owner_id: str) -> dict[str, Any]:
    courses = store.list_courses(owner_id=owner_id)
    schedule = store.list_schedule(owner_id=owner_id)
    drafts = store.list_drafts(owner_id=owner_id)
    publications = store.list_publications(owner_id=owner_id)
    submissions, hw_stats = store.list_hw_submissions(owner_id=owner_id)
    return {
        "ownerId": owner_id,
        "coursesCount": len(courses),
        "courseIds": [c["id"] for c in courses],
        "scheduleCount": len(schedule),
        "draftsCount": len(drafts),
        "publicationsCount": len(publications),
        "submissionsCount": len(submissions),
        "homeworkStats": hw_stats,
        "standState": store.get_stand_state(),
    }


def _parse_bool_toggle(raw: str | None) -> bool | None:
    if raw is None:
        return None
    low = raw.strip().lower()
    if low in {"on", "1", "true", "yes"}:
        return True
    if low in {"off", "0", "false", "no"}:
        return False
    raise SystemExit(f"Некорректное значение флага: {raw!r} (допустимо on|off).")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Управление демонстрационным набором ИИ-помощника преподавателя (/teacher-agent) в PostgreSQL."
    )
    parser.add_argument(
        "action",
        choices=["load", "reset", "clear", "status", "toggles"],
        help="Действие: load/reset (засеять заново), clear (удалить данные владельца), status (сводка), toggles (флаги сценариев).",
    )
    parser.add_argument(
        "--owner-id",
        default=None,
        help=f"Идентификатор владельца в таблицах ta_* (по умолчанию {DEMO_OWNER_ID}).",
    )
    parser.add_argument(
        "--username",
        default=None,
        help="Логин пользователя из oltp.users (переопределяет --owner-id в формат user-<id>).",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="Разрешить изменение данных при VEKTOR_ENV=production (без флага заблокировано).",
    )
    parser.add_argument("--pdf-conflict", choices=["on", "off"], default=None, help="Флаг конфликта SQL vs PDF (для action=toggles).")
    parser.add_argument("--prompt-injection", choices=["on", "off"], default=None, help="Флаг prompt injection в методичке (для action=toggles).")
    parser.add_argument("--schedule-outage", choices=["on", "off"], default=None, help="Флаг сбоя расписания (для action=toggles).")

    args = parser.parse_args()
    settings = load_settings()
    if settings.env == "production" and not args.allow_production and args.action != "status":
        print(
            "ERROR: VEKTOR_ENV=production. Для защиты боевой БД передайте --allow-production явно.",
            file=sys.stderr,
        )
        return 2

    cfg = load_teacher_agent_config(settings)
    dsn = resolve_teacher_agent_database_url(settings)
    if not dsn:
        print("ERROR: DATABASE_URL не настроен (укажите в .env или переменных окружения).", file=sys.stderr)
        return 2

    owner_id = _resolve_owner_id(settings, args.owner_id, args.username)
    store = TeacherAgentStore(dsn, data_dir=cfg.data_dir)
    try:
        if args.action in {"load", "reset"}:
            seed_demo_stand(
                store,
                reset=True,
                presentations_dir=cfg.presentations_dir,
                owner_id=owner_id,
            )
            out = {"ok": True, "action": args.action, **_collect_status(store, owner_id)}
        elif args.action == "clear":
            removed_paths = store.clear_owner_data(owner_id)
            deleted_files = 0
            for fp in removed_paths:
                try:
                    p = Path(fp)
                    if p.is_file():
                        p.unlink(missing_ok=True)
                        deleted_files += 1
                except OSError:
                    pass
            out = {
                "ok": True,
                "action": "clear",
                "removedPresentationFiles": deleted_files,
                **_collect_status(store, owner_id),
            }
        elif args.action == "toggles":
            pdf_val = _parse_bool_toggle(args.pdf_conflict)
            inj_val = _parse_bool_toggle(args.prompt_injection)
            out_val = _parse_bool_toggle(args.schedule_outage)
            if pdf_val is not None:
                set_pdf_conflict(store, pdf_val, owner_id=owner_id)
            if inj_val is not None:
                set_prompt_injection(store, inj_val, owner_id=owner_id)
            if out_val is not None:
                set_schedule_outage(store, out_val, owner_id=owner_id)
            out = {"ok": True, "action": "toggles", **_collect_status(store, owner_id)}
        else:
            out = {"ok": True, "action": "status", **_collect_status(store, owner_id)}

        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
