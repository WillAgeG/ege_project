"""Роуты курсов, расписания (.ics), черновиков, публикаций и чатов групп."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
import uuid

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse

from ..calendar_sync import _ics_escape
from ..config import Settings
from ..teacher_agent import (
    OfficePreviewError,
    build_course_pdf,
    build_course_pptx,
    get_preview_page_path,
    is_previewable_office_file,
    render_document_preview,
)
from .ta_common import (
    AddMaterialRequest,
    CancelLessonRequest,
    CreateCourseRequest,
    CreateLessonRequest,
    ExportCoursePdfRequest,
    ExportCoursePptxRequest,
    GroupMessageRequest,
    PatchDraftRequest,
    PublishDraftRequest,
    RescheduleLessonRequest,
    UpdateCourseRequest,
    UpdateCourseStepsRequest,
    _components,
    _resolve_context,
    _resolve_export_course_scope,
)


def register_course_routes(router: APIRouter, settings: Settings) -> None:
    """Регистрирует эндпоинты курсов, расписания, черновиков, презентаций и группового чата."""

    @router.get("/courses")
    async def list_courses(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {
            "ok": True,
            "courses": store.list_courses(owner_id=owner_id),
            "catalogCourses": store.list_published_catalog_courses(),
        }

    @router.post("/courses")
    async def create_course(request: Request, body: CreateCourseRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        cid = (body.courseId or f"crs-{uuid.uuid4().hex[:6]}").strip().lower()
        if store.get_course(cid) is not None:
            raise HTTPException(status_code=409, detail=f"Курс с ID «{cid}» уже существует.")
        created = store.create_course(
            course_id=cid,
            code=body.code,
            title=body.title,
            description=body.description,
            subject=body.subject,
            category_path=body.categoryPath,
            is_published=body.isPublished,
            groups=body.groups,
            owner_id=owner_id,
            template_steps=body.templateSteps,
        )
        return {"ok": True, "course": created}

    @router.patch("/courses/{course_id}")
    async def update_course(
        request: Request,
        course_id: str,
        body: UpdateCourseRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.update_course(
                course_id,
                owner_id,
                title=body.title,
                code=body.code,
                description=body.description,
                subject=body.subject,
                category_path=body.categoryPath,
                groups=body.groups,
                is_published=body.isPublished,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "course": updated}

    @router.post("/courses/{course_id}/invite-code/regenerate")
    async def regenerate_course_invite(request: Request, course_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.regenerate_invite_code(course_id, owner_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "course": updated}

    @router.delete("/courses/{course_id}")
    async def delete_course(request: Request, course_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            removed_paths = store.delete_course(course_id, owner_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        for fp in removed_paths:
            try:
                Path(fp).unlink(missing_ok=True)
            except OSError:
                pass
        return {"ok": True, "deletedCourseId": course_id}

    @router.put("/courses/{course_id}/steps")
    async def update_course_steps(
        request: Request,
        course_id: str,
        body: UpdateCourseStepsRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.update_course_steps(course_id, owner_id, body.steps)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "course": updated}

    @router.post("/courses/{course_id}/export-pptx")
    async def export_course_pptx(
        request: Request,
        course_id: str,
        body: ExportCoursePptxRequest,
    ) -> dict[str, Any]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        is_draft, course_meta, mod_num, mod_title, mod_sub, topics_payload = _resolve_export_course_scope(
            store, owner_id, course_id, body
        )
        pres = build_course_pptx(
            store=None if is_draft else store,
            presentations_dir=None if is_draft else cfg.presentations_dir,
            course=course_meta,
            scope_type=body.scopeType,
            module_number=mod_num,
            module_title=mod_title,
            module_subtitle=mod_sub,
            topics=topics_payload,
            media_dir=store.data_dir / "course_media",
            persist=not is_draft,
        )
        return {"ok": True, "presentation": pres}

    @router.post("/courses/{course_id}/export-pdf")
    async def export_course_pdf(
        request: Request,
        course_id: str,
        body: ExportCoursePdfRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        is_draft, course_meta, mod_num, mod_title, mod_sub, topics_payload = _resolve_export_course_scope(
            store, owner_id, course_id, body
        )
        doc = await asyncio.to_thread(
            build_course_pdf,
            course=course_meta,
            scope_type=body.scopeType,
            module_number=mod_num,
            module_title=mod_title,
            module_subtitle=mod_sub,
            topics=topics_payload,
            media_dir=store.data_dir / "course_media",
            include_answers=body.includeAnswers,
        )
        return {"ok": True, "document": doc}

    @router.post("/courses/{course_id}/materials")
    async def add_course_material(
        request: Request,
        course_id: str,
        body: AddMaterialRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            store.check_course_access(owner_id, course_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        mat = store.add_material(
            course_id=course_id,
            doc_id=f"{course_id}-doc",
            doc_title=body.docTitle.strip() or "Материалы курса",
            section=body.section.strip() or "Общие материалы",
            title=body.title.strip(),
            content_md=body.contentMd,
            deliverable_format=body.deliverableFormat,
            deadline=body.deadline,
            rubric=body.rubric,
        )
        return {"ok": True, "material": mat}

    @router.get("/schedule")
    async def list_schedule(
        request: Request,
        date_from: str | None = None,
        date_to: str | None = None,
        course_id: str | None = None,
        group_name: str | None = None,
        include_cancelled: bool = True,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        lessons = store.list_schedule(
            date_from=date_from,
            date_to=date_to,
            course_id=course_id,
            group_name=group_name,
            include_cancelled=include_cancelled,
            owner_id=owner_id,
        )
        return {"ok": True, "lessons": lessons}

    @router.get("/schedule.ics")
    async def schedule_ics(request: Request) -> Response:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        lessons = store.list_schedule(include_cancelled=False, owner_id=owner_id)
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//Vektor//University Teacher Schedule//RU",
            "CALSCALE:GREGORIAN",
            f"X-WR-TIMEZONE:{cfg.tz_name}",
        ]
        for l in lessons:
            d_clean = l["dateIso"].replace("-", "")
            s_clean = l["startTime"].replace(":", "") + "00"
            e_clean = l["endTime"].replace(":", "") + "00"
            summary = f"{l['courseTitle']} ({l['groupName']}) — {l['topic']}"
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{l['id']}@vektor.teacher-agent",
                    f"DTSTART;TZID={cfg.tz_name}:{d_clean}T{s_clean}",
                    f"DTEND;TZID={cfg.tz_name}:{d_clean}T{e_clean}",
                    f"SUMMARY:{_ics_escape(summary)}",
                    f"LOCATION:{_ics_escape(l['room'])}",
                    f"DESCRIPTION:{_ics_escape(l['kind'])}",
                    "END:VEVENT",
                ]
            )
        lines.append("END:VCALENDAR")
        return Response(
            content="\r\n".join(lines) + "\r\n",
            media_type="text/calendar; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    @router.post("/schedule")
    async def create_lesson(request: Request, body: CreateLessonRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            lesson = store.create_lesson(
                course_id=body.courseId,
                group_name=body.groupName,
                date_iso=body.dateIso,
                start_time=body.startTime,
                end_time=body.endTime,
                topic=body.topic,
                kind=body.kind,
                room=body.room,
                owner_id=owner_id,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "lesson": lesson}

    @router.post("/schedule/{lesson_id}/reschedule")
    async def reschedule_lesson(
        request: Request,
        lesson_id: str,
        body: RescheduleLessonRequest,
    ) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.reschedule_lesson(
                lesson_id,
                owner_id=owner_id,
                date_iso=body.dateIso,
                start_time=body.startTime,
                end_time=body.endTime,
                room=body.room,
                note=body.note,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        ann_draft = None
        if body.createAnnouncementDraft:
            res = tools.draft_schedule_change_announcement(
                owner_id=owner_id,
                lesson=updated,
                action="rescheduled",
                note=body.note,
            )
            ann_draft = res.get("draft")
        return {"ok": True, "lesson": updated, "announcementDraft": ann_draft}

    @router.post("/schedule/{lesson_id}/cancel")
    async def cancel_lesson(
        request: Request,
        lesson_id: str,
        body: CancelLessonRequest,
    ) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.cancel_lesson(lesson_id, owner_id=owner_id, note=body.note)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

        ann_draft = None
        if body.createAnnouncementDraft:
            res = tools.draft_schedule_change_announcement(
                owner_id=owner_id,
                lesson=updated,
                action="cancelled",
                note=body.note,
            )
            ann_draft = res.get("draft")
        return {"ok": True, "lesson": updated, "announcementDraft": ann_draft}

    @router.get("/drafts")
    async def list_drafts(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "drafts": store.list_drafts(owner_id=owner_id)}

    @router.get("/drafts/{draft_id}")
    async def get_draft(request: Request, draft_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        draft = store.get_draft(draft_id)
        if not draft:
            raise HTTPException(status_code=404, detail="Черновик не найден.")
        if draft["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет прав доступа к этому черновику.")
        return {"ok": True, "draft": draft}

    @router.patch("/drafts/{draft_id}")
    async def patch_draft(request: Request, draft_id: str, body: PatchDraftRequest) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            updated = store.update_draft(
                draft_id,
                owner_id=owner_id,
                title=body.title,
                content_md=body.contentMd,
                group_name=body.groupName,
                plan=body.plan,
                criteria=body.criteria,
                deadline=body.deadline,
                clear_deadline=body.clearDeadline,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "draft": updated}

    @router.post("/drafts/{draft_id}/preview")
    async def preview_draft(request: Request, draft_id: str) -> dict[str, Any]:
        _, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        res = tools.prepare_publish_preview(owner_id=owner_id, draft_id=draft_id)
        if not res.get("ok"):
            if res.get("needsDeadline"):
                raise HTTPException(
                    status_code=400,
                    detail={"needsDeadline": True, "message": res.get("error", "Укажите дедлайн.")},
                )
            msg = str(res.get("error") or "")
            if "не найден" in msg.lower():
                raise HTTPException(status_code=404, detail=msg)
            if "прав" in msg.lower():
                raise HTTPException(status_code=403, detail=msg)
            raise HTTPException(status_code=400, detail=msg)
        return res

    @router.post("/drafts/{draft_id}/cancel")
    async def cancel_draft_preview(request: Request, draft_id: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            draft = store.cancel_preview(draft_id, owner_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {"ok": True, "draft": draft}

    @router.post("/drafts/{draft_id}/publish")
    async def publish_draft(request: Request, draft_id: str, body: PublishDraftRequest) -> dict[str, Any]:
        store, tools, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        if store.get_draft(draft_id) is None:
            raise HTTPException(status_code=404, detail="Черновик не найден.")
        res = tools.confirm_publish_with_course_sync(
            owner_id=owner_id,
            draft_id=draft_id,
            preview_token=body.previewToken,
            expected_version=body.expectedVersion,
        )
        if not res.get("ok"):
            err = str(res.get("error") or "Не удалось опубликовать черновик.")
            if "прав" in err.lower() or "доступ" in err.lower():
                raise HTTPException(status_code=403, detail=err)
            raise HTTPException(status_code=409, detail=err)
        return res

    @router.get("/publications")
    async def list_publications(request: Request) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        return {"ok": True, "publications": store.list_publications(owner_id=owner_id)}

    @router.get("/presentations/{pres_id}/download")
    async def download_presentation(request: Request, pres_id: str) -> FileResponse:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        pres = store.get_presentation(pres_id)
        if not pres:
            raise HTTPException(status_code=404, detail="Презентация не найдена.")
        if pres["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет прав доступа к этой презентации.")
        fpath = Path(pres["filePath"])
        if not fpath.is_file():
            raise HTTPException(status_code=404, detail="Файл презентации отсутствует на диске.")
        return FileResponse(
            fpath,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            filename=pres["filename"],
            headers={"Cache-Control": "no-cache"},
        )

    @router.get("/pdfs/{pdf_id}/download")
    async def download_pdf_document(request: Request, pdf_id: str, inline: bool = False) -> FileResponse:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        doc = store.get_pdf_document(pdf_id)
        if not doc:
            raise HTTPException(status_code=404, detail="PDF-документ не найден.")
        if doc["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет прав доступа к этому PDF-документу.")
        fpath = Path(doc["filePath"])
        if not fpath.is_file():
            raise HTTPException(status_code=404, detail="PDF-файл отсутствует на диске.")
        return FileResponse(
            fpath,
            media_type="application/pdf",
            filename=doc["filename"],
            content_disposition_type="inline" if inline else "attachment",
            headers={"Cache-Control": "no-cache"},
        )

    @router.get("/files/{file_id}/download")
    async def download_generated_file(request: Request, file_id: str, inline: bool = False) -> FileResponse:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        doc = store.get_generated_file(file_id)
        if not doc:
            raise HTTPException(status_code=404, detail="Файл не найден.")
        if doc["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет прав доступа к этому файлу.")
        fpath = Path(doc["filePath"])
        if not fpath.is_file():
            raise HTTPException(status_code=404, detail="Файл отсутствует на диске.")
        return FileResponse(
            fpath,
            media_type=doc["mimeType"],
            filename=doc["filename"],
            content_disposition_type="inline" if inline else "attachment",
            headers={"Cache-Control": "no-cache"},
        )

    def _resolve_preview_artifact(
        request: Request,
        kind: str,
        item_id: str,
    ) -> tuple[Path, Path, str, str]:
        store, _, _, cfg = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        if kind == "presentation":
            doc = store.get_presentation(item_id)
            not_found_msg = "Презентация не найдена."
            forbidden_msg = "Нет прав доступа к этой презентации."
            route_prefix = f"/api/teacher-agent/presentations/{item_id}/preview"
        elif kind == "pdf":
            doc = store.get_pdf_document(item_id)
            not_found_msg = "PDF-документ не найден."
            forbidden_msg = "Нет прав доступа к этому PDF-документу."
            route_prefix = f"/api/teacher-agent/pdfs/{item_id}/preview"
        else:
            doc = store.get_generated_file(item_id)
            not_found_msg = "Файл не найден."
            forbidden_msg = "Нет прав доступа к этому файлу."
            route_prefix = f"/api/teacher-agent/generated-files/{item_id}/preview"

        if not doc:
            raise HTTPException(status_code=404, detail=not_found_msg)
        if doc["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail=forbidden_msg)
        fpath = Path(doc["filePath"])
        if not fpath.is_file():
            raise HTTPException(status_code=404, detail="Файл отсутствует на диске.")
        if kind == "file" and not is_previewable_office_file(fpath):
            raise HTTPException(
                status_code=422,
                detail="Этот формат файла не поддерживает постраничный предпросмотр.",
            )
        safe_id = "".join(ch for ch in item_id if ch.isalnum() or ch in "-_") or "item"
        cache_dir = Path(cfg.presentations_dir) / "_preview_cache" / f"{kind}_{safe_id}"
        return fpath, cache_dir, route_prefix, str(doc.get("filename") or fpath.name)

    async def _serve_preview_manifest(request: Request, kind: str, item_id: str) -> dict[str, Any]:
        fpath, cache_dir, route_prefix, filename = _resolve_preview_artifact(request, kind, item_id)
        try:
            manifest = await asyncio.to_thread(render_document_preview, fpath, cache_dir)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except OfficePreviewError as exc:
            raise HTTPException(status_code=503, detail=f"Не удалось отрендерить предпросмотр: {exc}") from exc

        pages_with_urls = [
            {**p, "url": f"{route_prefix}/{int(p['page'])}"}
            for p in manifest.get("pages", [])
        ]
        return {
            "ok": True,
            "kind": kind,
            "itemId": item_id,
            "filename": filename,
            **manifest,
            "pages": pages_with_urls,
        }

    async def _serve_preview_page(request: Request, kind: str, item_id: str, page: int) -> FileResponse:
        if page < 1:
            raise HTTPException(status_code=400, detail="Номер страницы должен быть больше 0.")
        fpath, cache_dir, _, _ = _resolve_preview_artifact(request, kind, item_id)
        try:
            page_path = get_preview_page_path(cache_dir, page)
        except FileNotFoundError:
            try:
                await asyncio.to_thread(render_document_preview, fpath, cache_dir)
                page_path = get_preview_page_path(cache_dir, page)
            except IndexError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except OfficePreviewError as exc:
                raise HTTPException(status_code=503, detail=f"Не удалось отрендерить предпросмотр: {exc}") from exc
            except FileNotFoundError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
        except IndexError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return FileResponse(
            page_path,
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=3600"},
        )

    @router.get("/presentations/{pres_id}/preview")
    async def preview_presentation(request: Request, pres_id: str) -> dict[str, Any]:
        return await _serve_preview_manifest(request, "presentation", pres_id)

    @router.get("/presentations/{pres_id}/preview/{page}")
    async def preview_presentation_page(request: Request, pres_id: str, page: int) -> FileResponse:
        return await _serve_preview_page(request, "presentation", pres_id, page)

    @router.get("/pdfs/{pdf_id}/preview")
    async def preview_pdf_document(request: Request, pdf_id: str) -> dict[str, Any]:
        return await _serve_preview_manifest(request, "pdf", pdf_id)

    @router.get("/pdfs/{pdf_id}/preview/{page}")
    async def preview_pdf_document_page(request: Request, pdf_id: str, page: int) -> FileResponse:
        return await _serve_preview_page(request, "pdf", pdf_id, page)

    @router.get("/generated-files/{file_id}/preview")
    async def preview_generated_file(request: Request, file_id: str) -> dict[str, Any]:
        return await _serve_preview_manifest(request, "file", file_id)

    @router.get("/generated-files/{file_id}/preview/{page}")
    async def preview_generated_file_page(request: Request, file_id: str, page: int) -> FileResponse:
        return await _serve_preview_page(request, "file", file_id, page)

    @router.get("/groups/{course_id}/{group_name}/messages")
    async def get_group_messages(request: Request, course_id: str, group_name: str) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, _, _ = _resolve_context(request, settings)
        try:
            store.check_course_access(owner_id, course_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {
            "ok": True,
            "messages": store.list_group_messages(course_id=course_id, group_name=group_name, owner_id=owner_id),
        }

    @router.post("/groups/{course_id}/{group_name}/messages")
    async def post_group_message(
        request: Request,
        course_id: str,
        group_name: str,
        body: GroupMessageRequest,
    ) -> dict[str, Any]:
        store, _, _, _ = _components(request)
        owner_id, scope, user_info = _resolve_context(request, settings)
        try:
            store.check_course_access(owner_id, course_id)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        sender_name = body.senderName
        if scope == "workspace" and user_info and sender_name == "Преподаватель (демо)":
            sender_name = str(user_info.get("name") or "Преподаватель")
        msg = store.post_group_message(
            course_id=course_id,
            group_name=group_name,
            sender_role=body.senderRole,
            sender_name=sender_name,
            body=body.body,
        )
        return {"ok": True, "message": msg}
