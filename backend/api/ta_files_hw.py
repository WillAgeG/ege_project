"""Роуты медиа/файлов курсов, chunked/TUS-загрузок и проверки домашних работ."""

from __future__ import annotations

import asyncio
import hmac
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote
import uuid
import xml.etree.ElementTree as ET
import zipfile

from fastapi import APIRouter, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse

from ..config import Settings
from ..media_storage import MediaValidationError, detect_and_validate_media
from .auth_docs import require_user
from ..teacher_agent import (
    AUTO_REVIEW_MODELS,
    DEFAULT_AUTO_REVIEW_MODEL_ID,
    build_auto_review_models,
    get_upload_runtime_config,
    parse_rubric_items,
    run_homework_autocheck,
)
from .ta_common import (
    AutoCheckHwRequest,
    CreateHwSubmissionRequest,
    GradeHwSubmissionRequest,
    UploadInitRequest,
    _ANY_FILE_SCOPES,
    _BLOCKED_FILE_EXTS,
    _COURSE_FILE_NAME_RE,
    _COURSE_IMG_NAME_RE,
    _EXT_TO_MIME,
    _FILE_EXT_MIMES,
    _FILE_UPLOAD_CHUNK_BYTES,
    _MAX_COURSE_FILE_BYTES,
    _assert_model_subscription_allowed,
    _components,
    _extract_docx_blocks,
    _render_pdf_preview_pages,
    _dsh_worker,
    _resolve_context,
    _resolve_live_catalog,
    _sanitize_public_turn_result,
    _upload_mgr,
)


def register_file_and_homework_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты медиа, файлов, чанковых/TUS загрузок и проверки ДЗ."""

    @router.post("/media")
    async def upload_course_media(
        request: Request,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        max_bytes = 8 * 1024 * 1024
        raw_bytes = await file.read(max_bytes + 1)
        try:
            mime, ext = detect_and_validate_media(raw_bytes, allow_pdf=False, max_bytes=max_bytes)
        except MediaValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if ext not in _EXT_TO_MIME:
            raise HTTPException(status_code=400, detail="Допустимы только PNG, JPG, WebP или GIF.")
        mgr = _upload_mgr(request)
        mgr.check_storage_quota(owner_id, len(raw_bytes))
        filename = f"img-{uuid.uuid4().hex[:14]}.{ext}"
        media_dir = store.data_dir / "course_media"
        media_dir.mkdir(parents=True, exist_ok=True)
        (media_dir / filename).write_bytes(raw_bytes)
        mgr.record_owner_upload(owner_id, filename, len(raw_bytes))
        return {
            "ok": True,
            "url": f"/api/teacher-agent/media/{filename}",
            "filename": filename,
            "mime": mime,
            "sizeBytes": len(raw_bytes),
        }

    @router.get("/media/{filename}")
    async def get_course_media(filename: str, request: Request) -> Response:
        m = _COURSE_IMG_NAME_RE.match(str(filename or "").strip())
        if not m:
            raise HTTPException(status_code=404, detail="Изображение не найдено.")
        store, _, _, _ = _components(request)
        require_user(request, settings)
        file_path = store.data_dir / "course_media" / m.group(0)
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Изображение не найдено.")
        raw = file_path.read_bytes()
        mime = _EXT_TO_MIME.get(m.group(1), "application/octet-stream")
        return Response(
            content=raw,
            media_type=mime,
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.post("/files")
    async def upload_course_file(
        request: Request,
        file: UploadFile = File(...),
        scope: str = Query(default="course", max_length=24),
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)

        orig_base = Path(str(file.filename or "file.bin")).name.strip()
        orig_name = (orig_base or "file")[:180]
        raw_ext = Path(orig_name).suffix.lstrip(".").lower()
        ext = re.sub(r"[^a-z0-9]", "", raw_ext)[:10] or "bin"
        if scope not in _ANY_FILE_SCOPES and ext in _BLOCKED_FILE_EXTS:
            raise HTTPException(status_code=400, detail="Запрещено загружать исполняемые файлы.")

        mgr = _upload_mgr(request)
        raw_cl = request.headers.get("content-length", "").strip()
        if raw_cl.isdigit() and int(raw_cl) > 4096:
            mgr.check_storage_quota(owner_id, int(raw_cl) - 4096)

        files_dir = store.data_dir / "course_files"
        files_dir.mkdir(parents=True, exist_ok=True)
        uid_hex = uuid.uuid4().hex[:14]
        stored_name = f"doc-{uid_hex}.{ext}"
        target_path = files_dir / stored_name

        total_bytes = 0
        try:
            with target_path.open("wb") as out_f:
                while True:
                    chunk = await file.read(_FILE_UPLOAD_CHUNK_BYTES)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > _MAX_COURSE_FILE_BYTES:
                        raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 5 ГБ).")
                    mgr.check_storage_quota(owner_id, total_bytes)
                    out_f.write(chunk)
        except HTTPException:
            target_path.unlink(missing_ok=True)
            raise
        except Exception:
            target_path.unlink(missing_ok=True)
            raise HTTPException(status_code=500, detail="Не удалось сохранить файл.")

        if total_bytes == 0:
            target_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Пустой файл загрузить нельзя.")

        is_image = scope not in _ANY_FILE_SCOPES and ext in _EXT_TO_MIME
        if is_image and total_bytes <= 20 * 1024 * 1024:
            try:
                _mime, det_ext = detect_and_validate_media(
                    target_path.read_bytes(), allow_pdf=False, max_bytes=20 * 1024 * 1024
                )
                if det_ext in _EXT_TO_MIME and det_ext != ext:
                    ext = det_ext
                    new_name = f"doc-{uid_hex}.{ext}"
                    new_path = files_dir / new_name
                    target_path.replace(new_path)
                    stored_name = new_name
            except MediaValidationError as exc:
                target_path.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        mgr.record_owner_upload(owner_id, stored_name, total_bytes)
        return {
            "ok": True,
            "url": f"/api/teacher-agent/files/{stored_name}",
            "filename": stored_name,
            "originalName": orig_name,
            "ext": ext,
            "sizeBytes": total_bytes,
            "maxBytes": _MAX_COURSE_FILE_BYTES,
            "isImage": is_image,
        }

    @router.get("/files/{filename}")
    async def get_course_file(
        filename: str,
        request: Request,
        name: str = Query(default="", max_length=180),
    ) -> Response:
        m = _COURSE_FILE_NAME_RE.match(str(filename or "").strip())
        if not m:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        store, _, _, _ = _components(request)
        require_user(request, settings)
        file_path = store.data_dir / "course_files" / m.group(0)
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Файл не найден.")
        ext = m.group(1).lower()
        mime = _FILE_EXT_MIMES.get(ext, "application/octet-stream")
        safe_dl = Path(str(name or "").replace("\r", " ").replace("\n", " ").strip()).name[:180] or m.group(0)
        disp_kind = "inline" if (ext == "pdf" or ext in _EXT_TO_MIME) else "attachment"
        return FileResponse(
            path=file_path,
            media_type=mime,
            headers={
                "Content-Disposition": f"{disp_kind}; filename*=UTF-8''{quote(safe_dl)}",
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "sandbox",
            },
        )

    @router.get("/files/{filename}/preview")
    async def preview_course_file(
        filename: str,
        request: Request,
    ) -> dict[str, Any]:
        m = _COURSE_FILE_NAME_RE.match(str(filename or "").strip())
        if not m:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        store, _, _, _ = _components(request)
        require_user(request, settings)
        file_path = store.data_dir / "course_files" / m.group(0)
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Файл не найден.")
        ext = m.group(1).lower()
        if ext == "pdf":
            cache_dir = store.data_dir / "course_files" / "_pdf_preview_220"
            pages = await asyncio.to_thread(_render_pdf_preview_pages, file_path, cache_dir)
            if pages:
                return {
                    "ok": True,
                    "kind": "pdf_pages",
                    "pages": [f"/api/teacher-agent/files/{m.group(0)}/page/{p}?v=220" for p in pages],
                }
            return {"ok": True, "kind": "pdf_fallback", "pages": []}
        if ext == "docx":
            try:
                blocks = _extract_docx_blocks(file_path)
            except (zipfile.BadZipFile, ET.ParseError, OSError, ValueError):
                return {"ok": True, "kind": "docx", "blocks": [], "error": "Не удалось разобрать содержимое DOCX."}
            return {"ok": True, "kind": "docx", "blocks": blocks}
        if ext in {"txt", "md", "csv", "log", "json"}:
            try:
                raw_bytes = file_path.read_bytes()[:65536]
                text = raw_bytes.decode("utf-8", errors="replace")
            except OSError:
                text = ""
            return {"ok": True, "kind": "text", "text": text}
        return {"ok": True, "kind": "binary", "blocks": []}

    @router.get("/files/{filename}/page/{page}")
    async def get_pdf_preview_page(
        filename: str,
        page: int,
        request: Request,
    ) -> Response:
        m = _COURSE_FILE_NAME_RE.match(str(filename or "").strip())
        if not m or m.group(1).lower() != "pdf" or page < 1 or page > 20:
            raise HTTPException(status_code=404, detail="Страница PDF не найдена.")
        store, _, _, _ = _components(request)
        require_user(request, settings)
        file_path = store.data_dir / "course_files" / m.group(0)
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail="Файл не найден.")
        cache_dir = store.data_dir / "course_files" / "_pdf_preview_220"
        page_path = cache_dir / f"{file_path.stem}-{page}.png"
        if not page_path.is_file():
            await asyncio.to_thread(_render_pdf_preview_pages, file_path, cache_dir, max(6, page))
        if not page_path.is_file():
            raise HTTPException(status_code=404, detail="Страница PDF не найдена.")
        return FileResponse(
            path=page_path,
            media_type="image/png",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @router.get("/uploads/config")
    async def get_uploads_config(request: Request) -> dict[str, Any]:
        _components(request)
        _resolve_context(request, settings)
        return get_upload_runtime_config()

    @router.post("/uploads/rustus-hook")
    async def handle_rustus_hook(request: Request) -> dict[str, Any]:
        _components(request)
        expected_secret = os.environ.get("RUSTUS_HOOK_SECRET", "").strip()
        if not expected_secret:
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "rustus_secret_not_configured",
                    "message": "RUSTUS_HOOK_SECRET не настроен на сервере.",
                },
            )
        got_secret = request.headers.get("x-rustus-secret", "").strip()
        if not hmac.compare_digest(got_secret, expected_secret):
            raise HTTPException(status_code=403, detail="Неверный секрет Rustus webhook.")

        hook_name = (request.headers.get("hook-name") or "").strip().lower()
        body = await request.json()
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="Некорректный формат хука Rustus.")
        if not hook_name:
            hook_name = str(body.get("hookName") or body.get("hook") or "").strip().lower()

        upload = body.get("upload") if isinstance(body.get("upload"), dict) else body
        tus_id = str(upload.get("id") or "").strip()
        meta = upload.get("metadata") if isinstance(upload.get("metadata"), dict) else {}
        filename = str(meta.get("filename") or meta.get("name") or upload.get("filename") or "file.bin")
        scope = str(meta.get("scope") or "material")
        size_bytes = int(upload.get("size") or upload.get("length") or 0)
        storage = str(upload.get("storage") or body.get("storage") or "file-storage")
        source_path = str(upload.get("path") or upload.get("file_path") or "")
        s3_key = str(upload.get("s3_key") or upload.get("key") or meta.get("s3_key") or "")

        mgr = _upload_mgr(request)
        if hook_name == "post-terminate":
            return mgr.terminate_tus_record(tus_id=tus_id)

        owner_id, _, _ = _resolve_context(request, settings)
        if hook_name == "pre-create":
            return mgr.validate_tus_pre_create(
                filename=filename,
                size_bytes=size_bytes,
                scope=scope,
                blocked_exts=_BLOCKED_FILE_EXTS,
                owner_id=owner_id,
            )
        if hook_name == "post-finish":
            s3_base = os.environ.get("RUSTUS_S3_PUBLIC_BASE_URL", "").strip()
            return mgr.finalize_tus_upload(
                tus_id=tus_id,
                owner_id=owner_id,
                filename=filename,
                size_bytes=size_bytes,
                scope=scope,
                storage=storage,
                source_path=source_path,
                s3_key=s3_key,
                s3_public_base_url=s3_base,
                ext_to_mime=_EXT_TO_MIME,
                validate_media_fn=detect_and_validate_media,
            )
        return {"ok": True, "ignoredHook": hook_name}

    @router.get("/uploads/tus/{tus_id}")
    async def get_tus_upload_result(tus_id: str, request: Request) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return _upload_mgr(request).get_tus_result(tus_id=tus_id, owner_id=owner_id)

    @router.post("/uploads/init")
    async def init_chunked_upload(body: UploadInitRequest, request: Request) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return _upload_mgr(request).init_session(
            owner_id=owner_id,
            filename=body.filename,
            size_bytes=body.sizeBytes,
            scope=body.scope,
            requested_chunk_size=body.chunkSize,
            fingerprint=body.fingerprint,
            blocked_exts=_BLOCKED_FILE_EXTS,
        )

    @router.get("/uploads/{upload_id}")
    async def get_chunked_upload_status(upload_id: str, request: Request) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return _upload_mgr(request).get_status(owner_id=owner_id, upload_id=upload_id)

    @router.put("/uploads/{upload_id}/chunks/{chunk_index}")
    async def put_chunked_upload_part(
        upload_id: str,
        chunk_index: int,
        request: Request,
    ) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        expected_sha = request.headers.get("x-chunk-sha256", "")
        return await _upload_mgr(request).write_chunk_stream(
            owner_id=owner_id,
            upload_id=upload_id,
            chunk_index=chunk_index,
            stream_iter=request.stream(),
            expected_sha256=expected_sha,
        )

    @router.post("/uploads/{upload_id}/complete")
    async def complete_chunked_upload(upload_id: str, request: Request) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return _upload_mgr(request).complete_session(
            owner_id=owner_id,
            upload_id=upload_id,
            ext_to_mime=_EXT_TO_MIME,
            validate_media_fn=detect_and_validate_media,
        )

    @router.delete("/uploads/{upload_id}")
    async def abort_chunked_upload(upload_id: str, request: Request) -> dict[str, Any]:
        _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return _upload_mgr(request).abort_session(owner_id=owner_id, upload_id=upload_id)

    @router.get("/homework/models")
    async def list_homework_autocheck_models(request: Request) -> dict[str, Any]:
        _, _, _, cfg = _components(request)
        _resolve_context(request, settings)
        return {
            "ok": True,
            "models": AUTO_REVIEW_MODELS,
            "defaultModelId": DEFAULT_AUTO_REVIEW_MODEL_ID,
            "liveEnabled": bool(cfg.enabled or settings.ai.enabled),
        }

    def _build_hw_directory(
        request: Request,
        store: Any,
        owner_id: str,
        scope: str,
        user_info: dict[str, Any] | None,
        q: str = "",
    ) -> dict[str, Any]:
        del scope
        directory = store.list_hw_directory(owner_id, q="")
        students_map = {str(x["name"]).strip().lower(): dict(x) for x in directory["students"] if x.get("name")}
        subjects_map = {str(x["name"]).strip().lower(): dict(x) for x in directory["subjects"] if x.get("name")}

        def _merge_student(name: str, subject: str = "") -> None:
            clean = str(name or "").strip()
            if not clean or "техподдержк" in clean.lower():
                return
            k = clean.lower()
            if k not in students_map:
                students_map[k] = {"name": clean, "group": "", "subject": str(subject or "").strip(), "source": "db"}
            elif subject and not students_map[k].get("subject"):
                students_map[k]["subject"] = str(subject).strip()

        def _merge_subject(name: str) -> None:
            clean = str(name or "").strip()
            if not clean or clean.lower() == "без предмета":
                return
            k = clean.lower()
            if k not in subjects_map:
                subjects_map[k] = {"name": clean, "kind": "subject", "courseId": ""}

        db = getattr(request.app.state, "db", None)
        uid = int(user_info["id"]) if (isinstance(user_info, dict) and user_info.get("id") is not None) else None
        if db is not None and uid is not None:
            try:
                profiles = db.list_tutor_profiles(uid) if hasattr(db, "list_tutor_profiles") else []
                for p in (profiles or []):
                    if isinstance(p, dict):
                        _merge_subject(str(p.get("subject") or p.get("subjectName") or ""))
            except Exception:
                pass
            try:
                bookings = db.list_bookings(uid, scope="tutor", limit=200) if hasattr(db, "list_bookings") else []
                for bk in (bookings or []):
                    if isinstance(bk, dict):
                        subj = str(bk.get("subjectName") or bk.get("subject") or "")
                        _merge_student(str(bk.get("studentName") or ""), subj)
                        _merge_subject(subj)
            except Exception:
                pass
            try:
                threads = db.list_chat_threads(uid, role="tutor", limit=100) if hasattr(db, "list_chat_threads") else []
                for th in (threads or []):
                    if isinstance(th, dict) and not th.get("isSupport"):
                        subj = str(th.get("subjectName") or "")
                        _merge_student(str(th.get("counterpartName") or ""), subj)
                        _merge_subject(subj)
            except Exception:
                pass

        students = list(students_map.values())
        groups = list(directory["groups"])
        subjects = list(subjects_map.values())
        assignments = list(directory["assignments"])
        needle = str(q or "").strip().lower()
        if needle:
            students = [
                x for x in students
                if needle in x["name"].lower() or needle in x.get("group", "").lower() or needle in x.get("subject", "").lower()
            ]
            groups = [
                x for x in groups
                if needle in x["name"].lower() or needle in x.get("courseTitle", "").lower() or needle in x.get("subject", "").lower()
            ]
            subjects = [x for x in subjects if needle in x["name"].lower()]
            assignments = [x for x in assignments if needle in x["title"].lower() or needle in x.get("subject", "").lower()]
        return {
            "students": students,
            "groups": groups,
            "subjects": subjects,
            "assignments": assignments,
        }

    @router.get("/homework/directory")
    async def get_homework_directory(
        request: Request,
        q: str | None = Query(default=None),
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        directory = _build_hw_directory(request, store, owner_id, scope, user_info, q=q or "")
        return {"ok": True, **directory}

    @router.get("/homework/submissions")
    async def list_homework_submissions(
        request: Request,
        status: str | None = Query(default=None),
        courseId: str | None = Query(default=None),
        group: str | None = Query(default=None),
        subject: str | None = Query(default=None),
        assignment: str | None = Query(default=None),
        q: str | None = Query(default=None),
    ) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        items, stats = store.list_hw_submissions(
            owner_id,
            status=status,
            course_id=courseId,
            group_name=group,
            subject=subject,
            assignment=assignment,
            search=q,
        )
        worker = _dsh_worker(request, settings)
        dsh_ready = bool((worker.status() or {}).get("ready"))
        models_list = build_auto_review_models(cfg, dsh_ready=dsh_ready)
        def_model = cfg.default_model_id if cfg.model_specs else DEFAULT_AUTO_REVIEW_MODEL_ID
        return {
            "ok": True,
            "submissions": items,
            "stats": stats,
            "directory": _build_hw_directory(request, store, owner_id, scope, user_info),
            "models": models_list,
            "defaultModelId": def_model,
            "liveEnabled": bool(cfg.enabled or settings.ai.enabled),
        }

    @router.post("/homework/submissions")
    async def create_homework_submission(
        body: CreateHwSubmissionRequest,
        request: Request,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        course_title = body.courseTitle.strip()
        subj = body.subject.strip()
        if body.courseId.strip() and not course_title:
            c = store.get_course(body.courseId.strip())
            if c and c.get("ownerId") == owner_id:
                course_title = str(c.get("title") or "")
                if not subj:
                    subj = str(c.get("subject") or "")
        effective_subject = subj or course_title or "Без предмета"
        rubric = parse_rubric_items(body.rubric, body.rubricText, max_score=body.maxScore)
        max_sc = max(1, sum(int(r.get("maxPoints") or 0) for r in rubric) if body.rubric or body.rubricText.strip() else body.maxScore)
        created = store.create_hw_submission(
            owner_id=owner_id,
            course_id=body.courseId.strip(),
            course_title=course_title or effective_subject,
            subject=effective_subject,
            assignment_title=body.assignmentTitle,
            assignment_prompt=body.assignmentPrompt,
            deliverable_format=body.deliverableFormat,
            deadline=body.deadline,
            rubric=rubric,
            max_score=max_sc,
            student_name=body.studentName,
            group_name=body.groupName,
            submission_text=body.submissionText,
            files=body.files[:8],
        )
        return {"ok": True, "submission": created, "stats": store.get_hw_submissions_stats(owner_id)}

    @router.post("/homework/submissions/{submission_id}/auto-check")
    async def auto_check_homework_submission(
        submission_id: str,
        body: AutoCheckHwRequest,
        request: Request,
    ) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        sub = store.get_hw_submission(submission_id, owner_id=owner_id)
        if not sub:
            raise HTTPException(status_code=404, detail="Работа не найдена.")
        live_cat = _resolve_live_catalog(request, store, cfg, include_disabled=False)
        _assert_model_subscription_allowed(
            store,
            cfg,
            owner_id,
            body.modelId,
            plan_overrides=live_cat.required_plans,
        )
        ai_review = await run_homework_autocheck(
            submission=sub,
            model_id=body.modelId,
            instructions=body.instructions,
            course_files_dir=store.data_dir / "course_files",
            ta_cfg=cfg,
            ai_cfg=settings.ai,
            dsh_worker=_dsh_worker(request, settings),
            owner_id=owner_id,
        )
        dsh_meta = ai_review.pop("dshUsage", None) if isinstance(ai_review, dict) else None
        if isinstance(ai_review, dict):
            ai_review = _sanitize_public_turn_result(ai_review)
        if isinstance(dsh_meta, dict) and isinstance(dsh_meta.get("usage"), dict) and int(dsh_meta["usage"].get("totalTokens") or 0) > 0:
            store.record_usage_log(
                owner_id=owner_id,
                session_id=f"hw-{submission_id}",
                request_id=f"hw-{submission_id}",
                agent_mode="homework",
                provider=str(dsh_meta.get("provider") or ""),
                model=str(dsh_meta.get("model") or ai_review.get("modelId") or ""),
                usage=dsh_meta["usage"],
                cost_usd=float(dsh_meta.get("costUsd") or 0.0),
                cost_rub=float(dsh_meta.get("costRub") or 0.0),
                duration_ms=int(dsh_meta.get("durationMs") or ai_review.get("durationMs") or 0),
            )
        updated = store.save_hw_ai_review(
            submission_id,
            owner_id,
            ai_review=ai_review,
            model_id=ai_review["modelId"],
            model_label=ai_review["modelLabel"],
        )
        return {"ok": True, "submission": updated, "aiReview": ai_review}

    @router.patch("/homework/submissions/{submission_id}/grade")
    async def grade_homework_submission(
        submission_id: str,
        body: GradeHwSubmissionRequest,
        request: Request,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.grade_hw_submission(
                submission_id,
                owner_id,
                status=body.status,
                grade=body.grade,
                score=body.score,
                teacher_comment=body.teacherComment,
                criteria_scores=body.criteriaScores,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, "submission": updated, "stats": store.get_hw_submissions_stats(owner_id)}

    @router.delete("/homework/submissions/{submission_id}")
    async def delete_homework_submission(
        submission_id: str,
        request: Request,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        if not store.delete_hw_submission(submission_id, owner_id):
            raise HTTPException(status_code=404, detail="Работа не найдена.")
        return {"ok": True, "stats": store.get_hw_submissions_stats(owner_id)}
