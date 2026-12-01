"""Headless API роуты обратной связи («Сообщить о баге» и «Сотрудничество») с вложениями до 20 МБ."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote
import uuid

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, ValidationError

from .. import fast_json as json

from ..config import Settings
from ..media_storage import (
    MediaValidationError,
    detect_and_validate_chat_file,
    detect_and_validate_media,
)
from .admin import _clamp_limit, _require_admin, current_admin_session
from .auth_docs import RateLimiter, client_ip, current_user, require_user
from .media import _sanitize_filename, _storage_from


class FeedbackReviewIn(BaseModel):
    status: str = Field(..., min_length=1, max_length=32)
    reviewNote: str = Field(default="", max_length=1000)


class SupportMessageIn(BaseModel):
    body: str = Field(default="", max_length=2000)


class SupportStatusIn(BaseModel):
    status: str = Field(..., min_length=1, max_length=32)


def _parse_context(raw: str | None) -> dict[str, Any]:
    txt = str(raw or "").strip()
    if not txt:
        return {}
    try:
        parsed = json.loads(txt)
    except Exception:
        return {}
    if not isinstance(parsed, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for k, v in list(parsed.items())[:24]:
        key = str(k or "").strip()[:64]
        if not key:
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            cleaned[key] = v[:400] if isinstance(v, str) else v
        else:
            cleaned[key] = str(v)[:400]
    return cleaned


def _format_mb(max_bytes: int) -> str:
    mb = max_bytes / (1024 * 1024)
    return f"{round(mb, 1):g}"


def create_feedback_router(settings: Settings) -> APIRouter:
    router = APIRouter()

    @router.post("/api/feedback")
    async def submit_feedback(
        request: Request,
        kind: str = Form("bug"),
        subject: str = Form(""),
        message: str = Form(...),
        contact: str = Form(""),
        author_name: str = Form(""),
        page_url: str = Form(""),
        context_json: str = Form("{}"),
        files: list[UploadFile] = File(default=[]),
    ) -> dict[str, Any]:
        limiter = getattr(request.app.state, "limiter", None)
        if limiter is None:
            limiter = RateLimiter(db_getter=lambda: getattr(request.app.state, "db", None))
            request.app.state.limiter = limiter
        limiter.check(f"feedback:ip:{client_ip(request)}", limit=10, window_sec=900)

        clean_kind = str(kind or "bug").strip().lower()
        if clean_kind not in ("bug", "cooperation"):
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_kind", "message": "Допустимые типы обращения: bug, cooperation."},
            )
        clean_message = str(message or "").strip()[:4000]
        if len(clean_message) < 3:
            raise HTTPException(
                status_code=400,
                detail={"code": "invalid_message", "message": "Опишите обращение подробнее (минимум 3 символа)."},
            )
        clean_contact = str(contact or "").strip()[:160]
        if clean_kind == "cooperation" and len(clean_contact) < 3:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "invalid_contact",
                    "message": "Укажите Telegram, телефон или email для обратной связи.",
                },
            )

        user = current_user(request, settings)
        clean_author = str(author_name or "").strip()[:120]
        if not clean_author and user is not None:
            clean_author = str(user.display_name or user.username or "").strip()[:120]
        if not clean_contact and user is not None:
            fallback_contact = str(getattr(user, "phone", "") or getattr(user, "email", "") or "").strip()
            if fallback_contact:
                clean_contact = fallback_contact[:160]

        max_bytes = int(settings.media.max_feedback_bytes)
        max_files = int(settings.media.max_feedback_files)
        limit_mb = _format_mb(max_bytes)

        validated_files: list[tuple[bytes, str, str, str]] = []
        total_bytes = 0
        for up in files or []:
            data = await up.read(max_bytes + 1)
            raw_fname = str(up.filename or "").strip()
            if not raw_fname and len(data) == 0:
                continue
            if len(validated_files) >= max_files:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "code": "too_many_files",
                        "message": f"Можно прикрепить не более {max_files} файлов к одному обращению.",
                    },
                )
            if len(data) > max_bytes or (total_bytes + len(data)) > max_bytes:
                raise MediaValidationError(
                    "file_too_large",
                    f"Максимальный размер вложений — {limit_mb} МБ.",
                    413,
                )
            mime, ext = detect_and_validate_media(
                data,
                allow_pdf=True,
                max_bytes=max_bytes,
            )
            total_bytes += len(data)
            validated_files.append((data, mime, ext, _sanitize_filename(raw_fname, ext)))

        ticket_id = f"fb-{uuid.uuid4().hex[:10]}"
        uid = int(user.id) if user is not None else None
        asset_ids: list[str] = []
        if validated_files:
            storage = _storage_from(request, settings)
            bucket = settings.media.s3_bucket_diplomas
            for data, mime, ext, clean_name in validated_files:
                asset_id = f"med-{uuid.uuid4().hex[:14]}"
                object_key = f"feedback/{ticket_id}/{asset_id}.{ext}"
                put_info = await storage.put_object(bucket, object_key, data, mime)
                request.app.state.db.create_media_asset(
                    asset_id=asset_id,
                    user_id=uid,
                    kind="feedback",
                    storage_driver=put_info["driver"],
                    bucket=bucket,
                    object_key=object_key,
                    content_type=mime,
                    size_bytes=put_info["sizeBytes"],
                    sha256=put_info["sha256"],
                    original_filename=clean_name,
                    public_url=None,
                )
                asset_ids.append(asset_id)

        clean_subject = str(subject or "").strip()[:200] or (
            "Сотрудничество с Вектор" if clean_kind == "cooperation" else "Баг на сайте Вектор"
        )
        ticket = request.app.state.db.create_feedback_ticket(
            {
                "kind": clean_kind,
                "subject": clean_subject,
                "message": clean_message,
                "contact": clean_contact,
                "authorName": clean_author,
                "pageUrl": str(page_url or "").strip()[:500],
                "context": _parse_context(context_json),
            },
            user_id=uid,
            asset_ids=asset_ids,
            ticket_id=ticket_id,
        )
        parsed_ctx = _parse_context(context_json)
        sup_tid = f"support:u:{uid}" if uid is not None else f"support:ticket:{ticket['id']}"
        sup_body = (
            f"[{clean_subject}] {clean_message}"
            if clean_subject not in ("Техподдержка (чат)", "Баг на сайте Вектор")
            else clean_message
        )
        sup_res: dict[str, Any] | None = None
        try:
            sup_res = request.app.state.db.create_support_message(
                sup_tid,
                sender_user_id=uid,
                sender_role="user",
                sender_name=clean_author or ("Гость" if uid is None else f"Пользователь #{uid}"),
                body=sup_body,
                user_id=uid,
                user_name=clean_author,
                user_role=str(getattr(user, "role", None) or parsed_ctx.get("role") or ("student" if uid is not None else "guest")),
                contact=clean_contact,
                asset_ids=asset_ids,
                feedback_ticket_id=ticket["id"],
                viewer_for_urls="admin",
            )
        except Exception:
            sup_res = None

        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            try:
                rt.publish(
                    request.app.state.db,
                    channel="all",
                    event_type="feedback.ticket.submitted",
                    title="Новое обращение в поддержку"
                    if clean_kind == "bug"
                    else "Новое предложение о сотрудничестве",
                    message=f"{ticket['id']} · {clean_subject}",
                    payload={
                        "ticketId": ticket["id"],
                        "kind": clean_kind,
                        "attachmentsCount": ticket.get("attachmentsCount", 0),
                    },
                )
                if sup_res and sup_res.get("thread") and sup_res.get("message"):
                    th = sup_res["thread"]
                    rt.publish(
                        request.app.state.db,
                        channel="all",
                        event_type="support.message",
                        title=f"Техподдержка {th.get('code') or ''} · {th.get('userName') or ''}",
                        message=str(th.get("lastMessage") or clean_message)[:120],
                        payload={
                            "threadId": th.get("threadId"),
                            "code": th.get("code"),
                            "userName": th.get("userName"),
                            "targetUserId": th.get("userId"),
                            "senderRole": "user",
                            "message": sup_res["message"],
                        },
                    )
            except Exception:
                pass

        tg = getattr(request.app.state, "telegram", None)
        if tg is not None:
            try:
                badge = "🐞 Новый баг-репорт" if clean_kind == "bug" else "🤝 Заявка на сотрудничество"
                snippet = clean_message[:300] + ("…" if len(clean_message) > 300 else "")
                att_names = ", ".join(
                    str(a.get("originalFilename") or "") for a in ticket.get("attachments") or []
                )
                lines = [
                    f"Тикет: {ticket['id']}",
                    f"Тема: {clean_subject}",
                ]
                if clean_author:
                    lines.append(f"От: {clean_author}")
                if clean_contact:
                    lines.append(f"Контакт: {clean_contact}")
                if ticket.get("attachmentsCount"):
                    lines.append(f"Вложения ({ticket['attachmentsCount']}): {att_names}")
                lines.append(f"Текст: {snippet}")
                await tg.notify_admin_alert(badge, "\n".join(lines))
            except Exception:
                pass

        return {"ok": True, "ticket": ticket}

    @router.get("/api/admin/feedback")
    async def admin_list_feedback(
        request: Request,
        kind: str = "all",
        status: str = "all",
        limit: int = 200,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        items = request.app.state.db.admin_list_feedback_tickets(
            kind=kind,
            status=status,
            limit=_clamp_limit(limit, default=200),
        )
        return {"ok": True, "tickets": items}

    @router.post("/api/admin/feedback/{ticket_id}/review")
    async def admin_review_feedback(
        ticket_id: str,
        payload: FeedbackReviewIn,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        updated = request.app.state.db.admin_review_feedback_ticket(
            ticket_id,
            status=payload.status,
            review_note=payload.reviewNote,
            reviewed_by=reviewer,
        )
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            try:
                rt.publish(
                    request.app.state.db,
                    channel="all",
                    event_type=f"admin.feedback.{updated['status']}",
                    title="Статус обращения обновлён",
                    message=f"{updated['id']} · {updated['status']}",
                    payload={"ticketId": updated["id"], "status": updated["status"]},
                )
            except Exception:
                pass
        return {"ok": True, "ticket": updated}

    @router.get("/api/admin/feedback/{ticket_id}/files/{asset_id}")
    async def admin_get_feedback_file(
        ticket_id: str,
        asset_id: str,
        request: Request,
        redirect: bool | None = None,
    ) -> Response:
        _require_admin(request, settings)
        asset = request.app.state.db.get_feedback_attachment_asset(ticket_id, asset_id)
        if not asset:
            raise HTTPException(
                status_code=404,
                detail={"code": "attachment_not_found", "message": "Вложение обращения не найдено."},
            )
        storage = _storage_from(request, settings)
        want_redirect = settings.media.private_presign_redirect if redirect is None else bool(redirect)
        if want_redirect:
            presigned = await storage.presign_get_url_async(asset["bucket"], asset["objectKey"])
            if isinstance(presigned, str) and presigned.startswith(("http://", "https://")):
                return RedirectResponse(
                    url=presigned,
                    status_code=307,
                    headers={
                        "Cache-Control": "private, no-store",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
        raw = await storage.get_object(asset["bucket"], asset["objectKey"])
        fname = quote(str(asset.get("originalFilename") or f"{asset_id}.bin"))
        return Response(
            content=raw,
            media_type=asset["contentType"],
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f"inline; filename*=UTF-8''{fname}",
            },
        )

    async def _extract_support_post_and_store_files(
        request: Request,
        *,
        thread_id: str,
        uploader_uid: int | None,
    ) -> tuple[str, list[str]]:
        content_type = str(request.headers.get("content-type") or "").lower()
        upload_files: list[Any] = []
        if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
            form = await request.form()
            body_text = str(form.get("body") or "")[:2000]
            upload_files = [item for item in form.getlist("files") if hasattr(item, "read")]
        else:
            try:
                raw_json = await request.json()
            except Exception as exc:
                raise HTTPException(
                    status_code=400,
                    detail={"code": "invalid_json", "message": "Некорректный JSON-запрос."},
                ) from exc
            try:
                parsed = SupportMessageIn.model_validate(raw_json)
            except ValidationError as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "validation_error", "message": str(exc)},
                ) from exc
            body_text = parsed.body

        asset_ids: list[str] = []
        if upload_files:
            max_bytes = int(settings.media.max_chat_bytes)
            max_files = int(settings.media.max_chat_files)
            limit_mb = _format_mb(max_bytes)
            validated_files: list[tuple[bytes, str, str, str]] = []
            total_bytes = 0
            for up in upload_files:
                data = await up.read(max_bytes + 1)
                raw_fname = str(getattr(up, "filename", "") or "").strip()
                if not raw_fname and len(data) == 0:
                    continue
                if len(validated_files) >= max_files:
                    raise HTTPException(
                        status_code=400,
                        detail={
                            "code": "too_many_files",
                            "message": f"Можно прикрепить не более {max_files} файлов к одному сообщению.",
                        },
                    )
                if len(data) > max_bytes or (total_bytes + len(data)) > max_bytes:
                    raise MediaValidationError(
                        "file_too_large",
                        f"Максимальный размер вложений — {limit_mb} МБ.",
                        413,
                    )
                mime, ext, _is_image = detect_and_validate_chat_file(
                    data, raw_fname, max_bytes=max_bytes
                )
                total_bytes += len(data)
                validated_files.append((data, mime, ext, _sanitize_filename(raw_fname, ext)))

            if validated_files:
                storage = _storage_from(request, settings)
                bucket = settings.media.s3_bucket_diplomas
                safe_tid = "".join(c if c.isalnum() or c in "._-" else "_" for c in thread_id)
                for data, mime, ext, clean_name in validated_files:
                    asset_id = f"med-{uuid.uuid4().hex[:14]}"
                    object_key = f"support/{safe_tid}/{asset_id}.{ext}"
                    put_info = await storage.put_object(bucket, object_key, data, mime)
                    request.app.state.db.create_media_asset(
                        asset_id=asset_id,
                        user_id=uploader_uid,
                        kind="feedback",
                        storage_driver=put_info["driver"],
                        bucket=bucket,
                        object_key=object_key,
                        content_type=mime,
                        size_bytes=put_info["sizeBytes"],
                        sha256=put_info["sha256"],
                        original_filename=clean_name,
                        public_url=None,
                    )
                    asset_ids.append(asset_id)

        if not str(body_text or "").strip() and not asset_ids:
            raise HTTPException(
                status_code=400,
                detail={"code": "empty_message", "message": "Введите текст сообщения или прикрепите файл."},
            )
        return body_text, asset_ids

    async def _serve_support_asset(
        request: Request,
        asset: dict[str, Any] | None,
        asset_id: str,
        redirect: bool | None,
    ) -> Response:
        if not asset:
            raise HTTPException(
                status_code=404,
                detail={"code": "attachment_not_found", "message": "Вложение техподдержки не найдено."},
            )
        storage = _storage_from(request, settings)
        want_redirect = settings.media.private_presign_redirect if redirect is None else bool(redirect)
        if want_redirect:
            presigned = await storage.presign_get_url_async(asset["bucket"], asset["objectKey"])
            if isinstance(presigned, str) and presigned.startswith(("http://", "https://")):
                return RedirectResponse(
                    url=presigned,
                    status_code=307,
                    headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
                )
        raw = await storage.get_object(asset["bucket"], asset["objectKey"])
        ctype = str(asset["contentType"] or "application/octet-stream")
        disp_kind = "inline" if (ctype.startswith("image/") or ctype == "application/pdf") else "attachment"
        fname = quote(str(asset.get("originalFilename") or f"{asset_id}.bin"))
        return Response(
            content=raw,
            media_type=ctype,
            headers={
                "Cache-Control": "private, max-age=300",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": f"{disp_kind}; filename*=UTF-8''{fname}",
            },
        )

    @router.get("/api/support/messages")
    async def user_support_messages_list(
        request: Request,
        mark_read: bool = True,
        limit: int = 120,
    ) -> dict[str, Any]:
        user = require_user(request, settings)
        tid = f"support:u:{int(user.id)}"
        res = request.app.state.db.list_support_messages(
            tid,
            viewer="user",
            user_id=int(user.id),
            mark_read=bool(mark_read),
            limit=_clamp_limit(limit, default=120),
        )
        return {"ok": True, **res}

    @router.post("/api/support/messages")
    async def user_support_message_send(request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        limiter = getattr(request.app.state, "limiter", None)
        if limiter is None:
            limiter = RateLimiter(db_getter=lambda: getattr(request.app.state, "db", None))
            request.app.state.limiter = limiter
        limiter.check(f"support_msg:{int(user.id)}", limit=40, window_sec=60)

        tid = f"support:u:{int(user.id)}"
        body_text, asset_ids = await _extract_support_post_and_store_files(
            request, thread_id=tid, uploader_uid=int(user.id)
        )
        sender_name = str(getattr(user, "display_name", "") or getattr(user, "username", "") or f"Пользователь #{user.id}").strip()
        contact = str(getattr(user, "phone", "") or getattr(user, "email", "") or "").strip()
        res = request.app.state.db.create_support_message(
            tid,
            sender_user_id=int(user.id),
            sender_role="user",
            sender_name=sender_name,
            body=body_text,
            user_id=int(user.id),
            user_name=sender_name,
            user_role=str(getattr(user, "role", "student") or "student"),
            contact=contact,
            asset_ids=asset_ids,
            viewer_for_urls="user",
        )
        th = res["thread"]
        msg = res["message"]
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            try:
                rt.publish(
                    request.app.state.db,
                    channel="all",
                    event_type="support.message",
                    title=f"Техподдержка {th['code']} · {th['userName']}",
                    message=str(th.get("lastMessage") or "")[:120],
                    payload={
                        "threadId": tid,
                        "code": th["code"],
                        "userName": th["userName"],
                        "targetUserId": int(user.id),
                        "senderRole": "user",
                        "message": msg,
                    },
                )
            except Exception:
                pass
        tg = getattr(request.app.state, "telegram", None)
        if tg is not None:
            try:
                snippet = str(body_text or "").strip()[:300]
                lines = [
                    f"Код: {th['code']} · {th['userName']} ({th['userRole']})",
                ]
                if contact:
                    lines.append(f"Контакт: {contact}")
                lines.append(f"Текст: {snippet or '📎 Вложение'}")
                await tg.notify_admin_alert("💬 Сообщение в техподдержку", "\n".join(lines))
            except Exception:
                pass
        return {"ok": True, **res}

    @router.post("/api/support/read")
    async def user_support_mark_read(request: Request) -> dict[str, Any]:
        user = require_user(request, settings)
        return request.app.state.db.mark_support_read(
            f"support:u:{int(user.id)}", viewer="user", user_id=int(user.id)
        )

    @router.get("/api/support/files/{asset_id}")
    async def user_support_file_get(
        asset_id: str,
        request: Request,
        redirect: bool | None = None,
    ) -> Response:
        user = require_user(request, settings)
        tid = f"support:u:{int(user.id)}"
        asset = request.app.state.db.get_support_attachment_asset(
            tid, asset_id, viewer="user", user_id=int(user.id)
        )
        return await _serve_support_asset(request, asset, asset_id, redirect)

    @router.get("/api/admin/support/threads")
    async def admin_support_threads_list(
        request: Request,
        status: str = "all",
        limit: int = 200,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        threads = request.app.state.db.list_admin_support_threads(
            status=status,
            limit=_clamp_limit(limit, default=200),
        )
        unread_total = sum(int(t.get("unreadCount") or 0) for t in threads)
        open_count = sum(1 for t in threads if t.get("status") in ("open", "in_progress"))
        return {
            "ok": True,
            "threads": threads,
            "unreadTotal": unread_total,
            "openCount": open_count,
        }

    @router.get("/api/admin/support/threads/{thread_id}/messages")
    async def admin_support_messages_list(
        thread_id: str,
        request: Request,
        limit: int = 200,
    ) -> dict[str, Any]:
        _require_admin(request, settings)
        res = request.app.state.db.list_support_messages(
            thread_id,
            viewer="admin",
            mark_read=True,
            limit=_clamp_limit(limit, default=200),
        )
        return {"ok": True, **res}

    @router.post("/api/admin/support/threads/{thread_id}/messages")
    async def admin_support_message_send(
        thread_id: str,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        adm_sess = current_admin_session(request, settings)
        adm_user = adm_sess["user"] if adm_sess else current_user(request, settings)
        adm_uid = int(adm_user.id) if adm_user is not None else None
        sender_name = (
            str(getattr(adm_user, "display_name", "") or getattr(adm_user, "username", "") or "").strip()
            or "Техподдержка Вектор"
        )
        body_text, asset_ids = await _extract_support_post_and_store_files(
            request, thread_id=thread_id, uploader_uid=adm_uid
        )
        res = request.app.state.db.create_support_message(
            thread_id,
            sender_user_id=adm_uid,
            sender_role="admin",
            sender_name=sender_name,
            body=body_text,
            asset_ids=asset_ids,
            viewer_for_urls="admin",
        )
        th = res["thread"]
        msg = res["message"]
        _ = reviewer
        rt = getattr(request.app.state, "realtime", None)
        if rt is not None:
            try:
                rt.publish(
                    request.app.state.db,
                    channel="all",
                    event_type="support.message",
                    title=f"Ответ техподдержки ({th['code']})",
                    message=str(th.get("lastMessage") or "")[:120],
                    payload={
                        "threadId": thread_id,
                        "code": th["code"],
                        "userName": th["userName"],
                        "targetUserId": th.get("userId"),
                        "senderRole": "admin",
                        "message": msg,
                    },
                )
            except Exception:
                pass
        return {"ok": True, **res}

    @router.post("/api/admin/support/threads/{thread_id}/status")
    async def admin_support_status_update(
        thread_id: str,
        payload: SupportStatusIn,
        request: Request,
    ) -> dict[str, Any]:
        reviewer = _require_admin(request, settings)
        th = request.app.state.db.admin_update_support_status(
            thread_id, status=payload.status, reviewed_by=reviewer
        )
        return {"ok": True, "thread": th}

    @router.get("/api/admin/support/threads/{thread_id}/files/{asset_id}")
    async def admin_support_file_get(
        thread_id: str,
        asset_id: str,
        request: Request,
        redirect: bool | None = None,
    ) -> Response:
        _require_admin(request, settings)
        asset = request.app.state.db.get_support_attachment_asset(
            thread_id, asset_id, viewer="admin"
        )
        return await _serve_support_asset(request, asset, asset_id, redirect)

    return router
