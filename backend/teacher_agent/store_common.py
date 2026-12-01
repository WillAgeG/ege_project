"""Общие константы и чистые утилиты для `TeacherAgentStore`."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import threading
from typing import Any
import uuid

from .. import fast_json as json


def _utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_json(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return fallback


def _dump_json(val: Any) -> str:
    return json.dumps(val, ensure_ascii=False, separators=(",", ":"))


VALID_HW_GRADES = frozenset({
    "",
    "excellent",
    "good",
    "satisfactory",
    "unsatisfactory",
    "passed",
    "failed",
    "revision",
})

HW_GRADE_TO_STATUS = {
    "": "pending",
    "excellent": "checked",
    "good": "checked",
    "satisfactory": "checked",
    "unsatisfactory": "checked",
    "passed": "checked",
    "failed": "checked",
    "revision": "needs_revision",
}


def _compute_draft_hash(
    *,
    kind: str,
    course_id: str,
    group_name: str,
    title: str,
    content_md: str,
    plan: list[Any],
    criteria: list[Any],
    deadline: str | None,
) -> str:
    payload = _dump_json(
        {
            "kind": kind,
            "course_id": course_id,
            "group_name": group_name,
            "title": title,
            "content_md": content_md,
            "plan": plan,
            "criteria": criteria,
            "deadline": deadline or "",
        }
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _calc_duration_min(start_time: str, end_time: str) -> int:
    try:
        sh, sm = map(int, start_time.split(":", 1))
        eh, em = map(int, end_time.split(":", 1))
        diff = (eh * 60 + em) - (sh * 60 + sm)
        return diff if diff > 0 else 90
    except (ValueError, AttributeError):
        return 90


def _derive_session_title(raw: str | None, fallback: str) -> str:
    clean = " ".join(str(raw or "").split())
    if not clean:
        return fallback
    if len(clean) <= 64:
        return clean
    return clean[:61].rstrip() + "..."

