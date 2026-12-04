"""Общие константы, Pydantic-схемы и хелперы для роутов ИИ преподавателя."""

from __future__ import annotations

import base64
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from typing import Any, Callable
import xml.etree.ElementTree as ET
import zipfile

from fastapi import HTTPException, Request
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field

from ..config import Settings
from ..teacher_agent import (
    ChunkUploadManager,
    DEFAULT_AUTO_REVIEW_MODEL_ID,
    DshSandboxWorker,
    LiveModelCatalog,
    TeacherAgentConfig,
    TeacherAgentOrchestrator,
    TeacherAgentStore,
    TeacherAgentTools,
    build_quota_summary,
    decorate_available_models,
    extract_course_hierarchy,
    format_reset_countdown_ru,
    is_model_free_quota,
    is_model_unlocked,
    list_paid_plans_public,
    load_dsh_worker_config,
    public_quota_summary,
    required_plan_for_model,
    resolve_live_model_catalog,
)
from ..teacher_agent.activity_trace import sanitize_activity_trace
from ..teacher_agent.seed import get_admin_case3_stand_state
from .auth_docs import RateLimiter, current_user


_COURSE_IMG_NAME_RE = re.compile(r"^img-[a-f0-9]{14}\.(png|jpg|jpeg|webp|gif)$")
_EXT_TO_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}
_COURSE_FILE_NAME_RE = re.compile(r"^doc-[a-f0-9]{14}\.([a-z0-9]{1,10})$")
_ANY_FILE_SCOPES = frozenset({"material", "homework"})
_BLOCKED_FILE_EXTS = frozenset({
    "exe", "bat", "cmd", "sh", "msi", "dmg", "app", "scr", "vbs", "ps1", "dll", "com", "pif", "jar"
})
_MAX_COURSE_FILE_BYTES = 5 * 1024 * 1024 * 1024  # 5 ГБ для любых учебных материалов
_FILE_UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 МБ
_FILE_EXT_MIMES = {
    "pdf": "application/pdf",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xls": "application/vnd.ms-excel",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "ppt": "application/vnd.ms-powerpoint",
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "css": "text/css; charset=utf-8",
    "xml": "application/xml; charset=utf-8",
    "yaml": "text/yaml; charset=utf-8",
    "yml": "text/yaml; charset=utf-8",
    "py": "text/x-python; charset=utf-8",
    "js": "text/javascript; charset=utf-8",
    "ts": "text/plain; charset=utf-8",
    "sql": "application/sql; charset=utf-8",
    "ipynb": "application/json; charset=utf-8",
    "zip": "application/zip",
    "rar": "application/vnd.rar",
    "7z": "application/x-7z-compressed",
    "tar": "application/x-tar",
    "gz": "application/gzip",
    "bz2": "application/x-bzip2",
    "rtf": "application/rtf",
    "odt": "application/vnd.oasis.opendocument.text",
    "ods": "application/vnd.oasis.opendocument.spreadsheet",
    "odp": "application/vnd.oasis.opendocument.presentation",
    "epub": "application/epub+zip",
    "djvu": "image/vnd.djvu",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
    "mkv": "video/x-matroska",
    "webm": "video/webm",
    "avi": "video/x-msvideo",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "ogg": "audio/ogg",
    "svg": "image/svg+xml",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}


class ChatRequest(BaseModel):
    message: str = Field(default="", max_length=8000)
    history: list[dict[str, Any]] = Field(default_factory=list)
    activeDraftId: str | None = None
    selectedCourse: str | None = None
    attachmentText: str | None = Field(default=None, max_length=200000)
    attachmentFilename: str | None = Field(default=None, max_length=255)
    attachmentImages: list[dict[str, Any]] = Field(default_factory=list)
    forceLocal: bool = False
    mode: str = Field(default="work", max_length=16)
    permMode: str = Field(default="turbo", max_length=16)
    model: str | None = Field(default=None, max_length=64)
    reasoningEffort: str | None = Field(default=None, max_length=24)
    sessionId: str | None = Field(default=None, max_length=64)


class UploadInitRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    sizeBytes: int = Field(..., ge=0)
    scope: str = Field(default="material", max_length=24)
    chunkSize: int | None = Field(default=None)
    fingerprint: str = Field(default="", max_length=200)


class CreateChatSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    model: str = Field(default="gigachat3", max_length=64)
    courseId: str | None = Field(default=None, max_length=64)


class PatchChatSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    model: str | None = Field(default=None, max_length=64)
    courseId: str | None = Field(default=None, max_length=64)
    isPinned: bool | None = None


class CreateWorkProjectRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=1000)
    instructions: str = Field(default="", max_length=4000)
    courseId: str | None = Field(default=None, max_length=64)
    color: str = Field(default="blue", max_length=24)
    sourceMode: str = Field(default="courses", max_length=24)
    files: list[dict[str, Any]] | None = None
    remoteConfig: dict[str, Any] | None = None
    isPinned: bool = False


class PatchWorkProjectRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    instructions: str | None = Field(default=None, max_length=4000)
    courseId: str | None = Field(default=None, max_length=64)
    clearCourse: bool = False
    color: str | None = Field(default=None, max_length=24)
    sourceMode: str | None = Field(default=None, max_length=24)
    files: list[dict[str, Any]] | None = None
    remoteConfig: dict[str, Any] | None = None
    isPinned: bool | None = None


class RemoteDisconnectRequest(BaseModel):
    provider: str = Field(..., pattern="^(gdrive|github)$")


class RemoteGDriveImportRequest(BaseModel):
    urlOrId: str = Field(..., min_length=3, max_length=500)


class RemoteGitHubImportRequest(BaseModel):
    repo: str = Field(..., min_length=3, max_length=400)
    branch: str = Field(default="", max_length=120)
    subpath: str = Field(default="", max_length=240)


class CreateWorkSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    permMode: str = Field(default="turbo", max_length=16)
    model: str = Field(default="gigachat3", max_length=64)
    courseId: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)
    isPinned: bool = False


class PatchWorkSessionRequest(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    status: str | None = Field(default=None, max_length=32)
    permMode: str | None = Field(default=None, max_length=16)
    model: str | None = Field(default=None, max_length=64)
    courseId: str | None = Field(default=None, max_length=64)
    activeDraftId: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)
    clearProject: bool = False
    isPinned: bool | None = None


class ReorderItemsRequest(BaseModel):
    orderedIds: list[str] = Field(default_factory=list, max_length=250)


class ReorderWorkSessionsRequest(BaseModel):
    orderedIds: list[str] = Field(default_factory=list, max_length=250)
    movedId: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)
    clearProject: bool = False


class DshWorkerRunRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    sessionId: str | None = Field(default=None, max_length=64)
    files: dict[str, str] = Field(default_factory=dict)
    timeoutSec: float | None = Field(default=None, ge=5.0, le=180.0)


class DshApprovalResolveRequest(BaseModel):
    decision: str = Field(..., min_length=1, max_length=24)


class SessionMessageRequest(BaseModel):
    message: str = Field(default="", max_length=8000)
    model: str | None = Field(default=None, max_length=64)
    modelLabel: str = Field(default="", max_length=120)
    reasoningEffort: str | None = Field(default=None, max_length=24)
    selectedCourse: str | None = None
    activeDraftId: str | None = None
    attachmentText: str | None = Field(default=None, max_length=200000)
    attachmentFilename: str | None = Field(default=None, max_length=255)
    attachmentImages: list[dict[str, Any]] = Field(default_factory=list)
    forceLocal: bool = False
    permMode: str | None = Field(default=None, max_length=16)
    workTools: dict[str, bool] | None = None
    projectId: str | None = Field(default=None, max_length=64)
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class DshQuestionAnswerRequest(BaseModel):
    answers: list[dict[str, Any]] = Field(default_factory=list)
    cancelled: bool = False


class AppendSessionEntryRequest(BaseModel):
    userContent: str = Field(..., min_length=1, max_length=8000)
    assistantContent: str = Field(..., min_length=1, max_length=20000)
    modelLabel: str = Field(default="", max_length=120)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    assistantMeta: dict[str, Any] = Field(default_factory=dict)
    model: str | None = Field(default=None, max_length=64)
    permMode: str | None = Field(default=None, max_length=16)
    courseId: str | None = Field(default=None, max_length=64)
    projectId: str | None = Field(default=None, max_length=64)


class RewindSessionRequest(BaseModel):
    messageId: str | None = Field(default=None, max_length=120)
    messageIndex: int | None = Field(default=None, ge=0, le=5000)


class DemoTogglesRequest(BaseModel):
    pdfConflict: bool | None = None
    promptInjection: bool | None = None
    scheduleOutage: bool | None = None


class CreateCourseRequest(BaseModel):
    courseId: str | None = Field(default=None, max_length=64)
    code: str = Field(default="", max_length=32)
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=2000)
    subject: str = Field(default="", max_length=120)
    categoryPath: str = Field(default="", max_length=320)
    isPublished: bool = True
    groups: list[str] = Field(default_factory=list)
    templateSteps: list[dict[str, Any]] = Field(default_factory=list)


class UpdateCourseRequest(BaseModel):
    code: str | None = Field(default=None, max_length=32)
    title: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    subject: str | None = Field(default=None, max_length=120)
    categoryPath: str | None = Field(default=None, max_length=320)
    isPublished: bool | None = None
    groups: list[str] | None = None


class UpdateCourseStepsRequest(BaseModel):
    steps: list[dict[str, Any]] = Field(default_factory=list)


class ExportCoursePptxRequest(BaseModel):
    scopeType: str = Field(..., pattern="^(topic|module)$")
    moduleId: str = Field(default="", max_length=120)
    topicId: str = Field(default="", max_length=120)
    moduleNumber: int = Field(default=1, ge=1, le=999)
    moduleTitle: str = Field(default="", max_length=240)
    moduleSubtitle: str = Field(default="", max_length=320)
    topicTitle: str = Field(default="", max_length=240)
    courseTitle: str = Field(default="", max_length=200)
    courseSubject: str = Field(default="", max_length=160)
    courseTone: str = Field(default="blue", max_length=32)
    topics: list[dict[str, Any]] = Field(default_factory=list)


class ExportCoursePdfRequest(ExportCoursePptxRequest):
    includeAnswers: bool = False


class AddMaterialRequest(BaseModel):
    docTitle: str = Field(default="Материалы курса", max_length=200)
    section: str = Field(default="Общие материалы", max_length=120)
    title: str = Field(..., min_length=1, max_length=200)
    contentMd: str = Field(default="", max_length=12000)
    deliverableFormat: str = Field(default="", max_length=240)
    deadline: str | None = Field(default=None, max_length=64)
    rubric: list[dict[str, Any]] = Field(default_factory=list)


class CreateLessonRequest(BaseModel):
    courseId: str = Field(..., min_length=1, max_length=64)
    groupName: str = Field(..., min_length=1, max_length=64)
    dateIso: str = Field(..., min_length=10, max_length=10)
    startTime: str = Field(..., min_length=4, max_length=8)
    endTime: str = Field(..., min_length=4, max_length=8)
    topic: str = Field(..., min_length=1, max_length=200)
    kind: str = Field(default="практика", max_length=64)
    room: str = Field(default="", max_length=120)


class RescheduleLessonRequest(BaseModel):
    dateIso: str = Field(..., min_length=10, max_length=10)
    startTime: str = Field(..., min_length=4, max_length=8)
    endTime: str = Field(..., min_length=4, max_length=8)
    room: str | None = Field(default=None, max_length=120)
    note: str = Field(default="", max_length=500)
    createAnnouncementDraft: bool = False


class CancelLessonRequest(BaseModel):
    note: str = Field(default="", max_length=500)
    createAnnouncementDraft: bool = False


class PatchDraftRequest(BaseModel):
    title: str | None = Field(default=None, max_length=240)
    contentMd: str | None = Field(default=None, max_length=20000)
    groupName: str | None = Field(default=None, max_length=64)
    plan: list[dict[str, Any]] | None = None
    criteria: list[dict[str, Any]] | None = None
    deadline: str | None = Field(default=None, max_length=64)
    clearDeadline: bool = False


class PublishDraftRequest(BaseModel):
    previewToken: str = Field(..., min_length=1, max_length=256)
    expectedVersion: int = Field(..., ge=1)


class GroupMessageRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    senderRole: str = Field(default="teacher", max_length=32)
    senderName: str = Field(default="Преподаватель (демо)", max_length=120)


class SpeechRequest(BaseModel):
    input: str = Field(..., min_length=1, max_length=2500)
    voice: str | None = Field(default=None, max_length=64)
    response_format: str = Field(default="wav", max_length=16)
    model: str | None = Field(default=None, max_length=120)


class EmbeddingsRequest(BaseModel):
    input: str | list[str]
    model: str | None = Field(default=None, max_length=120)


class RagSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=600)
    limit: int = Field(default=8, ge=1, le=20)
    scope: str = Field(default="all", max_length=24)
    includeProposal: bool = False


class TaskProposalRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1200)
    courseQuery: str = Field(default="", max_length=240)
    durationMin: int | None = Field(default=None, ge=0, le=600)
    topics: list[dict[str, Any]] | None = None
    homework: dict[str, Any] | bool | None = None
    model: str | None = Field(default=None, max_length=64)
    forceLocal: bool = False


class ApplyPublishAssignmentRequest(BaseModel):
    courseId: str = Field(..., min_length=1, max_length=64)
    moduleId: str = Field(default="", max_length=120)
    topicId: str = Field(default="", max_length=120)
    scope: str = Field(default="topic", pattern="^(topic|module)$")
    groupName: str = Field(default="", max_length=64)
    deadline: str = Field(default="", max_length=120)
    title: str = Field(default="", max_length=240)
    contentMd: str = Field(default="", max_length=32000)
    previewKey: str = Field(default="", max_length=180)
    previewToken: str = Field(default="", max_length=120)
    expectedVersion: int | None = Field(default=None, ge=1, le=10000)
    proposalMessageId: str = Field(default="", max_length=120)
    sessionId: str = Field(default="", max_length=120)
    sessionMode: str = Field(default="chat", max_length=16)
    messageId: str = Field(default="", max_length=120)


class CancelPublishAssignmentRequest(BaseModel):
    previewKey: str = Field(..., min_length=1, max_length=180)


class RevisePublishAssignmentRequest(BaseModel):
    previewKey: str = Field(..., min_length=1, max_length=180)
    title: str | None = Field(default=None, max_length=240)
    contentMd: str | None = Field(default=None, max_length=32000)
    deadline: str | None = Field(default=None, max_length=120)


class SendAnnouncementChatRequest(BaseModel):
    courseId: str = Field(..., min_length=1, max_length=64)
    groupName: str = Field(..., min_length=1, max_length=64)
    topic: str = Field(default="", max_length=240)
    eventDate: str = Field(default="", max_length=120)
    deadline: str = Field(default="", max_length=120)
    body: str = Field(..., min_length=1, max_length=4000)
    sessionId: str = Field(default="", max_length=120)
    sessionMode: str = Field(default="chat", max_length=16)
    messageId: str = Field(default="", max_length=120)


class ApplyCourseProposalRequest(BaseModel):
    proposalKind: str = Field(default="assignment", max_length=32)
    action: str = Field(..., pattern="^(create_new_course|supplement_existing)$")
    courseId: str = Field(default="", max_length=64)
    moduleId: str = Field(default="", max_length=120)
    placementMode: str = Field(default="new_topic", pattern="^(new_topic|extend_topic|materials_only)$")
    topicId: str = Field(default="", max_length=120)
    newCourseTitle: str = Field(default="", max_length=160)
    subject: str = Field(default="", max_length=120)
    categoryPath: str = Field(default="", max_length=320)
    groupName: str = Field(default="", max_length=64)
    moduleTitle: str = Field(default="", max_length=240)
    topicTitle: str = Field(default="", max_length=240)
    stepTitle: str = Field(default="", max_length=240)
    materialTitle: str = Field(default="", max_length=240)
    contentMd: str = Field(default="", max_length=32000)
    rubricText: str = Field(default="", max_length=2400)
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    topicsPlan: list[dict[str, Any]] = Field(default_factory=list)
    deliverableFormat: str = Field(default="Любой файл", max_length=160)
    checkMode: str = Field(default="manual", max_length=16)
    docTitle: str = Field(default="Материалы курса", max_length=200)
    section: str = Field(default="", max_length=120)
    sessionId: str = Field(default="", max_length=64)
    sessionMode: str = Field(default="chat", max_length=16)
    messageId: str = Field(default="", max_length=64)


class CreateHwSubmissionRequest(BaseModel):
    courseId: str = Field(default="", max_length=64)
    courseTitle: str = Field(default="", max_length=200)
    subject: str = Field(default="", max_length=200)
    assignmentTitle: str = Field(..., min_length=1, max_length=240)
    assignmentPrompt: str = Field(default="", max_length=6000)
    deliverableFormat: str = Field(default="Любой файл", max_length=160)
    deadline: str | None = Field(default=None, max_length=64)
    maxScore: int = Field(default=10, ge=1, le=100)
    rubricText: str = Field(default="", max_length=1200)
    rubric: list[dict[str, Any]] = Field(default_factory=list)
    studentName: str = Field(..., min_length=1, max_length=120)
    groupName: str = Field(default="", max_length=80)
    submissionText: str = Field(default="", max_length=24000)
    files: list[dict[str, Any]] = Field(default_factory=list)


class AutoCheckHwRequest(BaseModel):
    modelId: str = Field(default=DEFAULT_AUTO_REVIEW_MODEL_ID, max_length=64)
    instructions: str = Field(default="", max_length=1200)


class SubscriptionCheckoutRequest(BaseModel):
    planId: str = Field(..., min_length=1, max_length=24)
    method: str = Field(default="sbp", max_length=16)
    receiptEmail: str = Field(default="", max_length=254)
    returnPath: str = Field(default="/teacher", max_length=256)


class GradeHwSubmissionRequest(BaseModel):
    status: str | None = Field(default=None, max_length=24)
    grade: str | None = Field(default=None, max_length=32)
    score: int | None = Field(default=None, ge=0, le=100)
    teacherComment: str = Field(default="", max_length=4000)
    criteriaScores: list[dict[str, Any]] = Field(default_factory=list)


def _normalize_admin_phone_digits(raw: str | None) -> str:
    digits = re.sub(r"\D+", "", str(raw or ""))
    if len(digits) == 10:
        return "7" + digits
    if len(digits) == 11 and digits.startswith("8"):
        return "7" + digits[1:]
    return digits


def is_ta_admin_user(request: Request, settings: Settings, user: Any) -> bool:
    """Возвращает True только для администраторов (роль admin, флаг is_admin или белый список телефонов)."""
    if user is None:
        return False
    if bool(getattr(user, "is_admin", False)):
        return True
    if str(getattr(user, "role", "") or "").strip().lower() == "admin":
        return True
    phone_digits = _normalize_admin_phone_digits(getattr(user, "phone", ""))
    if phone_digits:
        allowed = {
            _normalize_admin_phone_digits(p)
            for p in (getattr(settings, "admin_allowed_phones", ()) or ())
            if p
        }
        if phone_digits in allowed:
            return True
        db = getattr(request.app.state, "db", None)
        if db is not None and hasattr(db, "is_admin_phone_whitelisted"):
            try:
                if db.is_admin_phone_whitelisted(phone_digits):
                    return True
            except Exception:
                pass
    return False


def _resolve_context(request: Request, settings: Settings) -> tuple[str, str, dict[str, Any] | None]:
    user = current_user(request, settings)
    if user is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "auth_required",
                "message": "Войдите в аккаунт, чтобы пользоваться ИИ-моделями.",
            },
        )

    if bool(getattr(settings, "phone_verification_required", False)) and not bool(getattr(user, "contact_verified", False)):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "phone_verification_required",
                "message": "Укажите номер телефона, чтобы пользоваться ИИ-помощником.",
            },
        )

    user_phone = str(getattr(user, "phone", "") or "").strip()
    if user_phone and bool(getattr(user, "contact_verified", False)):
        ta_store = getattr(request.app.state, "teacher_agent_store", None)
        if ta_store is not None and hasattr(ta_store, "claim_phone_subscription"):
            try:
                ta_store.claim_phone_subscription(user_phone, int(user.id))
            except Exception:
                pass

    user_display = str(getattr(user, "display_name", "") or getattr(user, "username", "") or "Преподаватель").strip()
    user_info = {
        "id": user.id,
        "name": user_display,
        "role": user.role,
        "isAdmin": is_ta_admin_user(request, settings, user),
    }
    return f"user-{user.id}", "workspace", user_info


def _components(
    request: Request,
) -> tuple[TeacherAgentStore, TeacherAgentTools, TeacherAgentOrchestrator, TeacherAgentConfig]:
    st = request.app.state
    store: TeacherAgentStore | None = getattr(st, "teacher_agent_store", None)
    tools: TeacherAgentTools | None = getattr(st, "teacher_agent_tools", None)
    orch: TeacherAgentOrchestrator | None = getattr(st, "teacher_agent", None)
    cfg: TeacherAgentConfig | None = getattr(st, "teacher_agent_config", None)
    if store is None or tools is None or orch is None or cfg is None:
        raise HTTPException(status_code=503, detail="Модуль ИИ-помощника преподавателя не инициализирован.")
    return store, tools, orch, cfg


def _dsh_worker(request: Request, settings: Settings | None = None) -> DshSandboxWorker:
    st = request.app.state
    worker: DshSandboxWorker | None = getattr(st, "dsh_worker", None)
    cfg: TeacherAgentConfig | None = getattr(st, "teacher_agent_config", None)
    tools: TeacherAgentTools | None = getattr(st, "teacher_agent_tools", None)
    orch: TeacherAgentOrchestrator | None = getattr(st, "teacher_agent", None)
    if worker is None:
        if cfg is None:
            raise HTTPException(status_code=503, detail="Модуль ИИ-помощника преподавателя не инициализирован.")
        eff_settings = settings if settings is not None else getattr(st, "settings", None)
        worker = DshSandboxWorker(load_dsh_worker_config(cfg, eff_settings))
        st.dsh_worker = worker
    if orch is not None:
        if getattr(orch, "dsh_worker", None) is None:
            orch.dsh_worker = worker
        if tools is not None and worker._mcp_bridge is None:
            worker.attach_vektor_mcp(tools, orch)
    return worker


def _resolve_live_catalog(
    request: Request | None,
    store: Any,
    cfg: TeacherAgentConfig,
    *,
    include_disabled: bool = False,
) -> LiveModelCatalog:
    """Возвращает актуальный снимок динамического каталога моделей без сетевых задержек."""
    st = getattr(request, "app", None)
    app_state = getattr(st, "state", None) if st is not None else None
    kv = getattr(app_state, "ai_key_vault", None) if app_state is not None else None
    monitor = getattr(app_state, "new_api_monitor", None) if app_state is not None else None
    channels = getattr(monitor, "_last_summary", None) if monitor is not None else None
    return resolve_live_model_catalog(
        cfg,
        store,
        key_vault=kv,
        new_api_channels=channels,
        include_disabled=include_disabled,
    )


def _assert_model_subscription_allowed(
    store: TeacherAgentStore,
    cfg: TeacherAgentConfig,
    owner_id: str,
    model_id: str | None,
    *,
    plan_overrides: dict[str, str] | None = None,
) -> None:
    if not getattr(cfg, "enforce_subscriptions", False):
        return
    clean_model = str(model_id or "").strip()
    if not clean_model:
        return
    sub = store.get_subscription(owner_id)
    if not is_model_unlocked(clean_model, sub.get("planId"), plan_overrides=plan_overrides):
        req = required_plan_for_model(clean_model, plan_overrides=plan_overrides)
        raise HTTPException(
            status_code=402,
            detail={
                "code": "subscription_required",
                "message": (
                    f"Модель доступна на тарифе «{req['name']}» ({req['priceFormatted']}/мес). "
                    "Бесплатно работают модели GigaChat."
                ),
                "requiredPlan": req["id"],
                "requiredPlanName": req["name"],
                "requiredPriceRub": int(req["priceRub"]),
            },
        )
    model_prices = store.get_model_prices_overrides() if hasattr(store, "get_model_prices_overrides") else None
    pricing_settings = store.get_pricing_settings() if hasattr(store, "get_pricing_settings") else None
    usd_rub_rate = float(pricing_settings["usdRubRate"]) if isinstance(pricing_settings, dict) else None
    if is_model_free_quota(clean_model, price_overrides=model_prices, usd_rub_rate=usd_rub_rate):
        return
    if hasattr(store, "get_owner_quota_summary"):
        quota = store.get_owner_quota_summary(
            owner_id,
            sub=sub,
            model_prices=model_prices,
            pricing_settings=pricing_settings,
        )
    else:
        overrides = store.get_plan_limits_overrides() if hasattr(store, "get_plan_limits_overrides") else None
        usage_5h = store.summarize_usage(owner_id, window_hours=5.0)
        usage_7d = store.summarize_usage(owner_id, window_hours=168.0)
        quota = build_quota_summary(
            sub.get("planId"),
            usage_5h,
            usage_7d,
            overrides=overrides,
            model_prices=model_prices,
            pricing_settings=pricing_settings,
        )
    if quota.get("exceeded"):
        win = str(quota.get("exceededWindow") or "7d")
        reset_at_5h = quota.get("resetAt5h")
        reset_at_7d = quota.get("resetAt7d")
        reset_at = quota.get("resetAt")
        reset_in_sec = quota.get("resetInSec")
        countdown = format_reset_countdown_ru(reset_in_sec)
        if win == "5h":
            msg = (
                f"Исчерпан 5-часовой лимит тарифа «{quota['planName']}». Лимит обновится через {countdown}. Вы также можете повысить тариф."
                if countdown
                else f"Исчерпан 5-часовой лимит тарифа «{quota['planName']}». Лимит восстановится автоматически по скользящему 5-часовому окну или после повышения тарифа."
            )
        else:
            msg = (
                f"Исчерпан недельный лимит тарифа «{quota['planName']}». Лимит обновится через {countdown}. Вы также можете повысить тариф."
                if countdown
                else f"Исчерпан недельный лимит тарифа «{quota['planName']}». Лимит восстановится по скользящему 7-дневному окну или после повышения тарифа."
            )
        headers = {"Retry-After": str(max(1, int(reset_in_sec)))} if (reset_in_sec is not None and int(reset_in_sec) > 0) else None
        raise HTTPException(
            status_code=429,
            headers=headers,
            detail={
                "code": "quota_exceeded",
                "window": win,
                "message": msg,
                "resetAt5h": reset_at_5h,
                "resetAt7d": reset_at_7d,
                "resetAt": reset_at,
                "resetInSec": reset_in_sec,
                "quota": public_quota_summary(quota),
            },
        )


def _resolve_and_assert_turn_model(
    request: Request | None,
    store: TeacherAgentStore,
    cfg: TeacherAgentConfig,
    owner_id: str,
    requested_model_id: str | None,
    *,
    force_local: bool = False,
) -> tuple[str | None, str | None, Any]:
    """Подбирает актуальную активную модель с безопасным fallback и проверяет тариф/лимит."""
    live_cat = _resolve_live_catalog(request, store, cfg, include_disabled=False)
    clean_req = str(requested_model_id or "").strip()
    if clean_req == "deepseek-harness":
        if not force_local:
            _assert_model_subscription_allowed(
                store,
                cfg,
                owner_id,
                clean_req,
                plan_overrides=live_cat.required_plans,
            )
        return clean_req, None, live_cat.resolve_spec(clean_req)

    sub = store.get_subscription(owner_id)
    spec, fallback_from, is_locked = live_cat.resolve_for_user(clean_req or None, sub.get("planId"))
    if is_locked and spec is not None and getattr(cfg, "enforce_subscriptions", False) and not force_local:
        _assert_model_subscription_allowed(
            store,
            cfg,
            owner_id,
            spec.id,
            plan_overrides=live_cat.required_plans,
        )
    if spec is None and not live_cat.specs and not force_local and bool(live_cat.required_plans or getattr(cfg, "model_specs", ())):
        raise HTTPException(
            status_code=503,
            detail={
                "code": "no_active_models",
                "message": "Сейчас все модели временно отключены администратором. Попробуйте позже.",
            },
        )
    if spec is not None and not force_local:
        _assert_model_subscription_allowed(
            store,
            cfg,
            owner_id,
            spec.id,
            plan_overrides=live_cat.required_plans,
        )
    eff_id = spec.id if spec is not None else None
    return eff_id, fallback_from, spec


def _is_subscription_demo_allowed(settings: Settings | None) -> bool:
    del settings
    return False


def _is_payments_configured(pay_cfg: Any) -> tuple[bool, str]:
    """Проверяет, включён ли активный провайдер оплаты и заданы ли его ключи."""
    if pay_cfg is None:
        return False, "none"
    active_prov = str(getattr(pay_cfg, "active_provider", "none") or "none").strip().lower()
    if active_prov == "tbank" and bool(getattr(pay_cfg, "tbank_configured", False)):
        return True, "tbank"
    if active_prov == "pally" and bool(getattr(pay_cfg, "pally_configured", False)):
        return True, "pally"
    if active_prov == "yookassa" and bool(getattr(pay_cfg, "yookassa_configured", False)):
        return True, "yookassa"
    return False, "none"


def _build_state_payload(
    store: TeacherAgentStore,
    cfg: TeacherAgentConfig,
    owner_id: str,
    scope: str,
    user_info: dict[str, Any] | None,
    *,
    dsh_worker: DshSandboxWorker | None = None,
    settings: Settings | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    chat_sessions = store.list_chat_sessions(owner_id=owner_id)
    work_sessions = store.list_work_sessions(owner_id=owner_id)
    if dsh_worker is not None and hasattr(dsh_worker, "list_session_workspace_files"):
        for ws in work_sessions:
            try:
                ws["workspaceFiles"] = dsh_worker.list_session_workspace_files(owner_id, ws["id"])
            except Exception:
                ws["workspaceFiles"] = []
    active_chat_id = chat_sessions[0]["id"] if chat_sessions else None
    active_work_id = work_sessions[0]["id"] if work_sessions else None
    dsh_status = dsh_worker.status() if dsh_worker is not None else None
    dsh_ready = bool((dsh_status or {}).get("ready"))
    sub = store.get_subscription(owner_id)
    overrides = store.get_plan_limits_overrides() if hasattr(store, "get_plan_limits_overrides") else None
    model_prices = store.get_model_prices_overrides() if hasattr(store, "get_model_prices_overrides") else None
    pricing_settings = store.get_pricing_settings() if hasattr(store, "get_pricing_settings") else None
    if hasattr(store, "get_owner_quota_summary"):
        quota_raw = store.get_owner_quota_summary(
            owner_id,
            sub=sub,
            overrides=overrides,
            model_prices=model_prices,
            pricing_settings=pricing_settings,
        )
    else:
        usage_5h = store.summarize_usage(owner_id, window_hours=5.0)
        usage_7d = store.summarize_usage(owner_id, window_hours=168.0)
        quota_raw = build_quota_summary(
            sub["planId"],
            usage_5h,
            usage_7d,
            overrides=overrides,
            model_prices=model_prices,
            pricing_settings=pricing_settings,
        )
    quota = public_quota_summary(quota_raw)
    live_cat = _resolve_live_catalog(request, store, cfg, include_disabled=False)
    raw_models = live_cat.public_models()
    available_models = decorate_available_models(
        raw_models,
        sub["planId"],
        plan_overrides=live_cat.required_plans,
    )
    plans_public = list_paid_plans_public(
        sub["planId"],
        available_models,
        overrides=overrides,
        plan_overrides=live_cat.required_plans,
    )
    pay_cfg = getattr(settings, "payments", None) if settings is not None else None
    payments_configured, active_prov = _is_payments_configured(pay_cfg)
    site_notice_rule: dict[str, Any] | None = None
    if hasattr(store, "get_notification_rule"):
        try:
            site_notice_rule = store.get_notification_rule("sub_expiry_24h_site")
        except Exception:
            site_notice_rule = None

    return {
        "ok": True,
        "ownerId": owner_id,
        "scope": scope,
        "authenticated": bool(user_info),
        "user": user_info,
        "standState": {},
        "adminStand": (
            get_admin_case3_stand_state(store, owner_id, tz_name=cfg.tz_name)
            if bool((user_info or {}).get("isAdmin"))
            else None
        ),
        "courses": store.list_courses(owner_id=owner_id),
        "catalogCourses": store.list_published_catalog_courses(),
        "schedule": store.list_schedule(include_cancelled=True, owner_id=owner_id),
        "materials": store.list_materials(owner_id=owner_id),
        "drafts": store.list_drafts(owner_id=owner_id),
        "publications": store.list_publications(owner_id=owner_id),
        "presentations": [
            {k: v for k, v in p.items() if k not in {"filePath", "s3Bucket", "s3Key"}}
            for p in store.list_presentations(owner_id=owner_id)
        ],
        "artifactsCount": store.count_user_artifacts(owner_id)["all"] if hasattr(store, "count_user_artifacts") else 0,
        "artifactsRetentionDays": int(getattr(cfg, "artifacts_retention_days", 30) or 30),
        "memorySummary": (
            store.get_user_memory_summary(owner_id)
            if hasattr(store, "get_user_memory_summary")
            else {"enabled": True, "count": 0, "hasInstructions": False}
        ),
        "groupMessages": store.list_group_messages(owner_id=owner_id),
        "traces": store.list_traces(limit=50, owner_id=owner_id),
        "pendingHomeworkCount": store.count_pending_hw_submissions(owner_id),
        "automationsSummary": store.summarize_automations(owner_id),
        "chatSessions": chat_sessions,
        "workProjects": store.list_work_projects(owner_id=owner_id),
        "remoteConnections": store.list_remote_connections(owner_id),
        "remoteOauth": {
            "google": bool(settings and settings.google.enabled),
            "github": bool(settings and settings.github.enabled),
        },
        "workSessions": work_sessions,
        "activeChatSessionId": active_chat_id,
        "activeChatMessages": store.list_chat_messages(active_chat_id, owner_id=owner_id) if active_chat_id else [],
        "activeWorkSessionId": active_work_id,
        "activeWorkMessages": store.list_work_messages(active_work_id, owner_id=owner_id) if active_work_id else [],
        "subscription": {**sub, "quota": quota},
        "subscriptionPlans": plans_public,
        "config": {
            "model": cfg.model,
            "baseUrl": cfg.base_url,
            "gigachatEnabled": cfg.enabled,
            "tzName": cfg.tz_name,
            "asrModel": cfg.asr_model,
            "ttsModel": cfg.tts_model,
            "ttsVoice": cfg.tts_voice,
            "embeddingsModel": cfg.embeddings_model,
            "realtimeUrl": f"{cfg.base_url}/realtime",
            "defaultModelId": live_cat.default_model_id,
            "modelsCatalogManaged": True,
            "harnessEngine": "deepseek-harness" if dsh_ready else "direct",
            "availableModels": available_models,
            "dshWorker": dsh_status,
            "subscriptionDemoEnabled": False,
            "paymentsConfigured": payments_configured,
            "paymentProvider": active_prov,
            "supportTelegram": "willagex",
            "enforceSubscriptions": bool(getattr(cfg, "enforce_subscriptions", False)),
            "expiryNotice": {
                "enabled": bool(site_notice_rule.get("enabled", True)),
                "leadHours": float(site_notice_rule.get("leadHours") or 24.0),
                "titleTemplate": str(site_notice_rule.get("titleTemplate") or ""),
                "bodyTemplate": str(site_notice_rule.get("bodyTemplate") or ""),
            } if isinstance(site_notice_rule, dict) else None,
        },
    }


_MAX_CHAT_IMAGES = 4
_MAX_CHAT_IMAGE_BYTES = 8 * 1024 * 1024
_MAX_CHAT_IMAGES_TOTAL_BYTES = 16 * 1024 * 1024
_MAX_CHAT_IMAGE_DIM = 1600
_CHAT_THUMB_DIM = 160
_MAX_CHAT_THUMB_DATAURL_CHARS = 32_000
_IMG_DATA_URL_RE = re.compile(
    r"^data:image/(jpeg|jpg|png|webp|gif);base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)


def _image_to_rgb(img: Image.Image) -> Image.Image:
    has_alpha = img.mode in {"RGBA", "LA"} or (img.mode == "P" and "transparency" in img.info)
    if not has_alpha:
        return img.convert("RGB")
    rgba = img.convert("RGBA")
    bg = Image.new("RGB", rgba.size, (255, 255, 255))
    bg.paste(rgba, mask=rgba.split()[3])
    return bg


def normalize_attachment_images(
    raw_images: list[dict[str, Any]] | None,
    raw_attachments: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Валидирует, нормализует (EXIF + ресайз до 1600px) и готовит миниатюры для изображений чата."""
    candidates: list[dict[str, Any]] = [
        item for item in (raw_images or []) if isinstance(item, dict) and item.get("dataUrl")
    ]
    if not candidates and raw_attachments:
        candidates = [
            item
            for item in raw_attachments
            if isinstance(item, dict) and str(item.get("kind") or "") == "image" and item.get("dataUrl")
        ]
    if not candidates:
        return []
    if len(candidates) > _MAX_CHAT_IMAGES:
        raise ValueError(f"Можно прикрепить не более {_MAX_CHAT_IMAGES} изображений за один запрос.")

    normalized: list[dict[str, Any]] = []
    total_raw_bytes = 0
    for idx, item in enumerate(candidates):
        raw_url = str(item.get("dataUrl") or "").strip()
        m = _IMG_DATA_URL_RE.match(raw_url)
        if not m:
            raise ValueError("Неподдерживаемый формат изображения. Разрешены только JPEG, PNG, WebP и GIF.")
        raw_sub = m.group(1).lower()
        canonical_sub = "jpeg" if raw_sub == "jpg" else raw_sub
        b64_clean = re.sub(r"\s+", "", m.group(2))
        try:
            raw_bytes = base64.b64decode(b64_clean, validate=True)
        except ValueError as exc:
            raise ValueError("Не удалось декодировать данные прикреплённого изображения.") from exc
        if not raw_bytes:
            raise ValueError("Прикреплённое изображение пустое.")
        if len(raw_bytes) > _MAX_CHAT_IMAGE_BYTES:
            raise ValueError("Размер одного изображения не должен превышать 8 МБ.")
        total_raw_bytes += len(raw_bytes)
        if total_raw_bytes > _MAX_CHAT_IMAGES_TOTAL_BYTES:
            raise ValueError("Суммарный размер изображений не должен превышать 16 МБ.")

        try:
            with Image.open(io.BytesIO(raw_bytes)) as opened:
                orig_fmt = str(opened.format or "").upper()
                opened.load()
                exif_data = opened.getexif()
                orientation = exif_data.get(274, 1) if exif_data else 1
                img = ImageOps.exif_transpose(opened)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError("Прикреплённый файл не является корректным изображением.") from exc

        if img.width <= 0 or img.height <= 0:
            raise ValueError("Прикреплённое изображение имеет нулевой размер.")

        needs_reencode = (
            max(img.width, img.height) > _MAX_CHAT_IMAGE_DIM
            or len(raw_bytes) > 1_500_000
            or orientation not in (None, 1)
            or orig_fmt not in {"JPEG", "PNG", "WEBP", "GIF"}
        )

        if needs_reencode:
            llm_img = img.copy()
            if max(llm_img.width, llm_img.height) > _MAX_CHAT_IMAGE_DIM:
                llm_img.thumbnail((_MAX_CHAT_IMAGE_DIM, _MAX_CHAT_IMAGE_DIM), Image.Resampling.LANCZOS)
            has_alpha = llm_img.mode in {"RGBA", "LA"} or (llm_img.mode == "P" and "transparency" in llm_img.info)
            encoded_bytes: bytes | None = None
            llm_mime = "image/jpeg"
            if has_alpha:
                png_buf = io.BytesIO()
                llm_img.save(png_buf, format="PNG", optimize=True)
                if png_buf.tell() <= 1_200_000:
                    encoded_bytes = png_buf.getvalue()
                    llm_mime = "image/png"
            if encoded_bytes is None:
                jpg_buf = io.BytesIO()
                _image_to_rgb(llm_img).save(jpg_buf, format="JPEG", quality=84, optimize=True)
                encoded_bytes = jpg_buf.getvalue()
                llm_mime = "image/jpeg"
            llm_bytes = encoded_bytes
            llm_data_url = f"data:{llm_mime};base64,{base64.b64encode(llm_bytes).decode('ascii')}"
        else:
            llm_bytes = raw_bytes
            llm_mime = f"image/{canonical_sub}"
            llm_data_url = f"data:{llm_mime};base64,{b64_clean}"

        thumb_img = img.copy()
        thumb_img.thumbnail((_CHAT_THUMB_DIM, _CHAT_THUMB_DIM), Image.Resampling.LANCZOS)
        thumb_buf = io.BytesIO()
        _image_to_rgb(thumb_img).save(thumb_buf, format="JPEG", quality=72, optimize=True)
        thumb_data_url = f"data:image/jpeg;base64,{base64.b64encode(thumb_buf.getvalue()).decode('ascii')}"
        if len(thumb_data_url) > _MAX_CHAT_THUMB_DATAURL_CHARS:
            thumb_data_url = ""

        clean_name = Path(str(item.get("name") or f"photo-{idx + 1}.jpg").replace("\\", "/")).name.strip()[:120]
        if not clean_name:
            clean_name = f"photo-{idx + 1}.jpg"

        normalized.append(
            {
                "name": clean_name,
                "mimeType": llm_mime,
                "llmDataUrl": llm_data_url,
                "thumbDataUrl": thumb_data_url,
                "rawBytes": llm_bytes,
            }
        )

    return normalized


def _safe_att_list(
    items: list[dict[str, Any]] | None,
    *,
    normalized_images: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    norm_list = list(normalized_images or [])
    used_norm: set[int] = set()
    for item in (items or [])[:6]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")[:120]
        kind = str(item.get("kind") or "file")[:24]
        entry: dict[str, Any] = {"name": name, "kind": kind}
        if kind == "image":
            matched_thumb = ""
            if normalized_images is not None:
                for idx, ni in enumerate(norm_list):
                    if idx not in used_norm and (ni.get("name") == name or not name):
                        used_norm.add(idx)
                        matched_thumb = str(ni.get("thumbDataUrl") or "")
                        break
                if not matched_thumb:
                    for idx, ni in enumerate(norm_list):
                        if idx not in used_norm:
                            used_norm.add(idx)
                            matched_thumb = str(ni.get("thumbDataUrl") or "")
                            break
            else:
                raw_url = str(item.get("dataUrl") or "").strip()
                if raw_url and len(raw_url) <= _MAX_CHAT_THUMB_DATAURL_CHARS and _IMG_DATA_URL_RE.match(raw_url):
                    matched_thumb = raw_url
            if matched_thumb:
                entry["dataUrl"] = matched_thumb
        out.append(entry)

    if normalized_images:
        for idx, ni in enumerate(norm_list):
            if idx in used_norm or len(out) >= 6:
                continue
            entry = {"name": str(ni.get("name") or "")[:120], "kind": "image"}
            if ni.get("thumbDataUrl"):
                entry["dataUrl"] = str(ni["thumbDataUrl"])
            out.append(entry)
    return out


def _sanitize_public_dsh_worker(dsh_worker: Any) -> Any:
    """Убирает внутренние поля стоимости (`costUsd`, `costRub`) из метаданных DSH worker."""
    if not isinstance(dsh_worker, dict):
        return dsh_worker
    return {k: v for k, v in dsh_worker.items() if k not in {"costUsd", "costRub"}}


def _sanitize_public_turn_result(res: Any) -> Any:
    """Убирает внутренние суммы стоимости (`costUsd`, `costRub`) из ответа ассистента для пользователя."""
    if not isinstance(res, dict):
        return res
    cleaned = {k: v for k, v in res.items() if k not in {"costUsd", "costRub"}}
    if "dshWorker" in cleaned and isinstance(cleaned["dshWorker"], dict):
        cleaned["dshWorker"] = _sanitize_public_dsh_worker(cleaned["dshWorker"])
    return cleaned


def _build_assistant_meta(res: dict[str, Any], orig_query: str, *, force_local: bool = False) -> dict[str, Any]:
    reply_txt = str(res.get("reply") or res.get("error") or "")
    is_err = (not bool(res.get("ok", True))) or ("таймаут" in reply_txt.lower() and "повторите запрос" in reply_txt.lower())
    return {
        "origQuery": str(orig_query or "")[:2000],
        "traceId": res.get("traceId") or "",
        "needsClarification": bool(res.get("needsClarification")),
        "courseChoices": res.get("courseChoices") or [],
        "presentation": res.get("presentation") or None,
        "pdfDocument": res.get("pdfDocument") or None,
        "generatedFiles": res.get("generatedFiles") or [],
        "hasDraft": bool(res.get("draft") or res.get("preview")),
        "readOnlyBlocked": bool(res.get("readOnlyBlocked")),
        "suggestedMode": res.get("suggestedMode") or None,
        "triggeredCommand": res.get("triggeredCommand") or res.get("autoCommand") or None,
        "triggeredAuto": bool(res.get("autoTriggered")),
        "toolRouter": res.get("toolRouter") or "",
        "routerDecision": res.get("routerDecision") or None,
        "toolsCalled": res.get("toolsCalled") or [],
        "sources": (res.get("sources") or [])[:8],
        "uiBlocks": res.get("uiBlocks") or [],
        "scheduleCard": res.get("scheduleCard") or None,
        "searchCard": res.get("searchCard") or None,
        "requirementsCard": res.get("requirementsCard") or None,
        "courseProposal": res.get("courseProposal") or None,
        "publishProposal": res.get("publishProposal") or None,
        "announcementProposal": res.get("announcementProposal") or None,
        "reviewCard": res.get("reviewCard") or None,
        "dshWorker": _sanitize_public_dsh_worker(res.get("dshWorker")) or None,
        "activityTrace": sanitize_activity_trace(res.get("activityTrace")),
        "automationsChanged": bool(res.get("automationsChanged")),
        "fallbackFrom": res.get("fallbackFrom") or None,
        "modelUsed": res.get("modelUsed") or None,
        "effectiveModel": res.get("effectiveModel") or None,
        "modelFallbackFrom": res.get("modelFallbackFrom") or None,
        "canRetryLocal": bool(is_err and not force_local),
    }


def _translate_store_err(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


def _resolve_export_course_scope(
    store: TeacherAgentStore,
    owner_id: str,
    course_id: str,
    body: ExportCoursePptxRequest,
) -> tuple[bool, dict[str, Any], int, str, str, list[dict[str, Any]]]:
    is_draft = course_id == "__draft__"
    if not is_draft:
        course_obj = store.get_course(course_id)
        if not course_obj:
            raise HTTPException(status_code=404, detail="Курс не найден.")
        if course_obj["ownerId"] != owner_id:
            raise HTTPException(status_code=403, detail="Нет прав доступа к курсу.")
    else:
        course_obj = {
            "id": "__draft__",
            "title": body.courseTitle or "Новый курс",
            "subject": body.courseSubject,
            "tone": body.courseTone,
            "groups": [],
            "templateSteps": [],
        }

    course_meta = {
        "id": course_obj["id"],
        "ownerId": owner_id,
        "title": body.courseTitle or course_obj.get("title") or "Учебный курс",
        "subject": body.courseSubject or course_obj.get("subject") or "",
        "tone": body.courseTone or course_obj.get("tone") or "blue",
        "groups": course_obj.get("groups") or [],
    }

    mod_num = body.moduleNumber
    mod_title = body.moduleTitle
    mod_sub = body.moduleSubtitle
    topics_payload = [t for t in body.topics if isinstance(t, dict)]

    if topics_payload:
        if body.scopeType == "topic":
            picked = next(
                (t for t in topics_payload if body.topicId and t.get("id") == body.topicId),
                topics_payload[0],
            )
            topics_payload = [picked]
    else:
        mods = extract_course_hierarchy(course_obj.get("templateSteps") or [])
        if body.scopeType == "module":
            mod = next((m for m in mods if body.moduleId and m["id"] == body.moduleId), None)
            if mod is None and not body.moduleId and mods:
                mod = mods[0]
            if mod is None:
                raise HTTPException(status_code=404, detail="Модуль не найден в программе курса.")
            mod_num = mod["number"]
            mod_title = mod_title or mod["title"]
            mod_sub = mod_sub or mod["subtitle"]
            topics_payload = mod["topics"]
        else:
            found_mod: dict[str, Any] | None = None
            found_topic: dict[str, Any] | None = None
            for m in mods:
                for t in m["topics"]:
                    if body.topicId and t["id"] == body.topicId:
                        found_mod = m
                        found_topic = t
                        break
                if found_topic is not None:
                    break
            if found_topic is None and not body.topicId and mods and mods[0]["topics"]:
                found_mod = mods[0]
                found_topic = mods[0]["topics"][0]
            if found_topic is None or found_mod is None:
                raise HTTPException(status_code=404, detail="Тема не найдена в программе курса.")
            mod_num = found_mod["number"]
            mod_title = mod_title or found_mod["title"]
            mod_sub = mod_sub or found_mod["subtitle"]
            topics_payload = [found_topic]

    return is_draft, course_meta, mod_num, mod_title, mod_sub, topics_payload


def _extract_docx_blocks(file_path: Path) -> list[dict[str, Any]]:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    blocks: list[dict[str, Any]] = []
    with zipfile.ZipFile(file_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return blocks
        with zf.open("word/document.xml") as doc_stream:
            raw_xml = doc_stream.read(2 * 1024 * 1024)
    root = ET.fromstring(raw_xml)
    body = root.find(f"{w_ns}body")
    if body is None:
        return blocks

    def _para_text(p_el: ET.Element) -> str:
        parts: list[str] = []
        for t_el in p_el.iter(f"{w_ns}t"):
            if t_el.text:
                parts.append(t_el.text)
        return "".join(parts).strip()

    for child in body:
        if len(blocks) >= 300:
            break
        if child.tag == f"{w_ns}p":
            txt = _para_text(child)
            if not txt:
                continue
            is_heading = False
            p_pr = child.find(f"{w_ns}pPr")
            if p_pr is not None:
                p_style = p_pr.find(f"{w_ns}pStyle")
                if p_style is not None:
                    val = str(p_style.attrib.get(f"{w_ns}val") or "").lower()
                    if "heading" in val or "title" in val or val.startswith("h"):
                        is_heading = True
            blocks.append({"type": "heading" if is_heading else "paragraph", "text": txt})
        elif child.tag == f"{w_ns}tbl":
            rows_data: list[list[str]] = []
            for tr in child.findall(f"{w_ns}tr"):
                cells: list[str] = []
                for tc in tr.findall(f"{w_ns}tc"):
                    cell_txt = " ".join(
                        t for p in tc.findall(f"{w_ns}p") if (t := _para_text(p))
                    ).strip()
                    cells.append(cell_txt)
                if any(cells):
                    rows_data.append(cells)
            if rows_data:
                blocks.append({"type": "table", "rows": rows_data})
    return blocks


def _render_pdf_preview_pages(file_path: Path, cache_dir: Path, max_pages: int = 6) -> list[int]:
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        return []
    cache_dir.mkdir(parents=True, exist_ok=True)
    stem = file_path.stem
    first_page = cache_dir / f"{stem}-1.png"
    if not first_page.is_file():
        subprocess.run(
            [pdftoppm, "-png", "-r", "220", "-f", "1", "-l", str(max_pages), str(file_path), str(cache_dir / stem)],
            check=False,
            timeout=15,
            capture_output=True,
        )
    pages: list[int] = []
    for idx in range(1, max_pages + 1):
        p = cache_dir / f"{stem}-{idx}.png"
        if p.is_file() and p.stat().st_size > 0:
            pages.append(idx)
    return pages


def _upload_mgr(request: Request) -> ChunkUploadManager:
    store, _, _, _ = _components(request)
    return ChunkUploadManager(store.data_dir / "course_files")


def _ta_env_int(name: str, default: int, *, minimum: int = 1) -> int:
    raw = str(os.environ.get(name, "") or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


class TaInflightLimiter:
    """Потокобезопасный ограничитель числа одновременных ИИ-запросов/SSE-стримов на пользователя."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict[str, int] = {}

    def acquire(self, owner_id: str, *, bucket: str = "chat", max_concurrent: int = 3) -> None:
        key = f"{bucket}:{owner_id}"
        cap = max(1, int(max_concurrent))
        with self._lock:
            cur = self._active.get(key, 0)
            if cur >= cap:
                raise HTTPException(
                    status_code=429,
                    headers={"Retry-After": "3"},
                    detail={
                        "code": "too_many_concurrent_requests",
                        "message": "Слишком много одновременных запросов к ИИ. Дождитесь завершения текущего ответа.",
                    },
                )
            self._active[key] = cur + 1

    def release(self, owner_id: str, *, bucket: str = "chat") -> None:
        key = f"{bucket}:{owner_id}"
        with self._lock:
            cur = self._active.get(key, 0)
            if cur <= 1:
                self._active.pop(key, None)
            else:
                self._active[key] = cur - 1


def _check_ta_rate_limit(
    request: Request,
    owner_id: str,
    *,
    bucket: str = "chat",
    limit: int | None = None,
    window_sec: int | None = None,
) -> None:
    """Проверяет sliding-window rate-limit для ИИ-маршрутов конкретного пользователя."""
    if bucket == "dsh":
        eff_limit = limit if limit is not None else _ta_env_int("TA_DSH_RATE_LIMIT", 10)
        eff_window = window_sec if window_sec is not None else _ta_env_int("TA_DSH_RATE_WINDOW_SEC", 60)
    elif bucket == "compact":
        eff_limit = limit if limit is not None else _ta_env_int("TA_COMPACT_RATE_LIMIT", 12)
        eff_window = window_sec if window_sec is not None else _ta_env_int("TA_COMPACT_RATE_WINDOW_SEC", 60)
    elif bucket == "chat":
        eff_limit = limit if limit is not None else _ta_env_int("TA_CHAT_RATE_LIMIT", 30)
        eff_window = window_sec if window_sec is not None else _ta_env_int("TA_CHAT_RATE_WINDOW_SEC", 60)
    else:
        eff_limit = max(1, int(limit if limit is not None else 30))
        eff_window = max(1, int(window_sec if window_sec is not None else 60))

    limiter = getattr(request.app.state, "limiter", None)
    if limiter is None:
        limiter = RateLimiter(db_getter=lambda: getattr(request.app.state, "db", None))
        request.app.state.limiter = limiter
    limiter.check(f"ta:{bucket}:{owner_id}", limit=eff_limit, window_sec=eff_window)


def _acquire_ta_inflight(
    request: Request,
    owner_id: str,
    *,
    bucket: str = "chat",
    max_concurrent: int | None = None,
) -> Callable[[], None]:
    """Занимает слот параллельного ИИ-вызова и возвращает идемпотентный коллбэк освобождения."""
    inflight = getattr(request.app.state, "ta_inflight_limiter", None)
    if not isinstance(inflight, TaInflightLimiter):
        inflight = TaInflightLimiter()
        request.app.state.ta_inflight_limiter = inflight

    if max_concurrent is not None:
        eff_max = max(1, int(max_concurrent))
    elif bucket == "dsh":
        eff_max = _ta_env_int("TA_MAX_CONCURRENT_DSH", 2)
    else:
        eff_max = _ta_env_int("TA_MAX_CONCURRENT_STREAMS", 3)

    inflight.acquire(owner_id, bucket=bucket, max_concurrent=eff_max)
    lock = threading.Lock()
    released = False

    def _release_once() -> None:
        nonlocal released
        with lock:
            if released:
                return
            released = True
        inflight.release(owner_id, bucket=bucket)

    return _release_once
