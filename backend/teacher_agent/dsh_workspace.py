"""Изоляция рабочих каталогов, стейджинг файлов и сбор артефактов для DeepSeek Harness."""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
import re
import shutil
from typing import Any
import uuid

from .activity_trace import _ext_from_file


_SESSION_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{1,48}$")
_MAX_STAGED_FILES = 12
_MAX_FILE_BYTES = 256 * 1024
_MAX_TOTAL_BYTES = 1024 * 1024
_MAX_BINARY_STAGED_FILES = 4
_MAX_BINARY_FILE_BYTES = 8 * 1024 * 1024
_MAX_BINARY_TOTAL_BYTES = 16 * 1024 * 1024

def _owner_slug(owner_id: str) -> str:
    clean = str(owner_id or "demo-teacher").strip() or "demo-teacher"
    return hashlib.sha256(clean.encode("utf-8")).hexdigest()[:16]


def _session_slug(session_id: str) -> str:
    raw = str(session_id or "").strip()
    if _SESSION_SLUG_RE.match(raw):
        return raw
    return f"s-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]}" if raw else f"s-{uuid.uuid4().hex[:12]}"


def session_paths(
    root_dir: Path,
    owner_id: str,
    session_id: str,
) -> tuple[Path, Path, Path, Path]:
    """Возвращает изолированные каталоги `(session_root, dsh_home, workspace, tmp_dir)`."""
    root_res = root_dir.resolve()
    sess_root = (root_res / "owners" / _owner_slug(owner_id) / "sessions" / _session_slug(session_id)).resolve()
    if not sess_root.is_relative_to(root_res):
        raise ValueError("Некорректный путь сессии песочницы.")
    dsh_home = sess_root / "dsh_home"
    workspace = sess_root / "workspace"
    tmp_dir = sess_root / "tmp"
    return sess_root, dsh_home, workspace, tmp_dir


def clear_owner_workspace(root_dir: Path, owner_id: str) -> bool:
    """Полностью удаляет песочницу DeepSeek Harness указанного владельца с диска."""
    clean_owner = str(owner_id or "").strip()
    if not clean_owner:
        return False
    root_res = root_dir.resolve()
    owner_root = (root_res / "owners" / _owner_slug(clean_owner)).resolve()
    if not owner_root.is_relative_to(root_res) or owner_root == root_res:
        return False
    if not owner_root.exists():
        return False
    shutil.rmtree(owner_root, ignore_errors=True)
    return True


def _has_persisted_dsh_session(dsh_home: Path, session_slug: str) -> bool:
    """Проверяет, есть ли на диске сохранённые файлы сессии DeepSeek Harness."""
    sessions_root = dsh_home / "sessions"
    if sessions_root.is_dir():
        try:
            for ws_dir in sessions_root.iterdir():
                if ws_dir.is_dir() and (ws_dir / session_slug).exists():
                    return True
        except OSError:
            pass
    proj_file = dsh_home / "storages" / "session_projcache" / "sessions" / f"{session_slug}.json"
    return proj_file.exists()


def _clear_persisted_dsh_session_state(dsh_home: Path, session_slug: str | None = None) -> None:
    """Удаляет только сохранённое состояние сессий в `dsh_home`, не затрагивая `workspace`, `.cache` и `profiles`."""
    sessions_root = dsh_home / "sessions"
    proj_sessions = dsh_home / "storages" / "session_projcache" / "sessions"
    if session_slug:
        if sessions_root.is_dir():
            try:
                for ws_dir in sessions_root.iterdir():
                    target = ws_dir / session_slug
                    if target.exists():
                        shutil.rmtree(target, ignore_errors=True)
            except OSError:
                pass
        proj_file = proj_sessions / f"{session_slug}.json"
        try:
            proj_file.unlink(missing_ok=True)
        except OSError:
            pass
        return
    if sessions_root.exists():
        shutil.rmtree(sessions_root, ignore_errors=True)
    if proj_sessions.exists():
        shutil.rmtree(proj_sessions, ignore_errors=True)


def _is_session_already_exists_error(exc: BaseException) -> bool:
    low = str(exc or "").lower()
    return "session" in low and "already exists" in low


def _resolve_safe_stage_path(ws_res: Path, raw_name: str) -> tuple[str, Path] | None:
    if "\x00" in str(raw_name):
        return None
    clean_name = Path(str(raw_name or "").replace("\\", "/")).name.strip()
    if not clean_name or clean_name in {".", ".."} or clean_name.startswith("."):
        return None
    clean_name = re.sub(r"[^A-Za-zА-Яа-яЁё0-9._-]", "_", clean_name)[:120]
    if not clean_name or clean_name in {".", ".."}:
        return None
    target = (ws_res / clean_name).resolve()
    if target.parent != ws_res or target.is_symlink():
        return None
    return clean_name, target


def stage_workspace_files(
    workspace: Path,
    files: dict[str, str] | None,
    *,
    overwrite: bool = True,
) -> list[str]:
    """Безопасно раскладывает до 12 текстовых/кодовых файлов в песочницу (без traversal и симлинков)."""
    if not files:
        return []
    ws_res = workspace.resolve()
    ws_res.mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    total_bytes = 0
    for raw_name, raw_content in files.items():
        if len(staged) >= _MAX_STAGED_FILES:
            break
        resolved = _resolve_safe_stage_path(ws_res, raw_name)
        if resolved is None:
            continue
        clean_name, target = resolved
        if not overwrite and target.exists():
            staged.append(clean_name)
            continue
        encoded = str(raw_content or "").encode("utf-8", errors="replace")
        if len(encoded) > _MAX_FILE_BYTES:
            encoded = encoded[:_MAX_FILE_BYTES]
        if total_bytes + len(encoded) > _MAX_TOTAL_BYTES:
            break
        target.write_bytes(encoded)
        total_bytes += len(encoded)
        staged.append(clean_name)
    return sorted(staged)


def stage_workspace_binary_files(
    workspace: Path,
    files: dict[str, bytes] | None,
    *,
    overwrite: bool = True,
) -> list[str]:
    """Безопасно раскладывает до 4 бинарных изображений в песочницу (без traversal и симлинков)."""
    if not files:
        return []
    ws_res = workspace.resolve()
    ws_res.mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    total_bytes = 0
    for raw_name, raw_content in files.items():
        if len(staged) >= _MAX_BINARY_STAGED_FILES:
            break
        resolved = _resolve_safe_stage_path(ws_res, raw_name)
        if resolved is None:
            continue
        clean_name, target = resolved
        if not overwrite and target.exists():
            staged.append(clean_name)
            continue
        payload = bytes(raw_content or b"")
        if not payload or len(payload) > _MAX_BINARY_FILE_BYTES:
            continue
        if total_bytes + len(payload) > _MAX_BINARY_TOTAL_BYTES:
            break
        target.write_bytes(payload)
        total_bytes += len(payload)
        staged.append(clean_name)
    return sorted(staged)


_DATA_IMAGE_URL_RE = re.compile(r"^data:(image/[a-zA-Z0-9.+-]+);base64,(.+)$", re.IGNORECASE | re.DOTALL)
_MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}


def build_dsh_multimodal_input(
    prompt: str,
    attachment_images: list[dict[str, Any]] | None = None,
) -> str | list[dict[str, Any]]:
    """Формирует мультимодальный массив content-blocks для `Session.run(input=[...])` или возвращает строку."""
    clean_prompt = str(prompt or "").strip()
    if not attachment_images:
        return clean_prompt
    image_blocks: list[dict[str, Any]] = []
    for item in attachment_images:
        if len(image_blocks) >= _MAX_BINARY_STAGED_FILES:
            break
        if not isinstance(item, dict):
            continue
        b64_data = ""
        mime = str(item.get("mimeType") or "").strip().lower()
        if mime == "image/jpg":
            mime = "image/jpeg"
        raw_bytes = item.get("rawBytes")
        if isinstance(raw_bytes, (bytes, bytearray)) and len(raw_bytes) > 0:
            b64_data = base64.b64encode(bytes(raw_bytes)).decode("ascii")
            if not mime:
                mime = "image/png"
        else:
            raw_url = str(item.get("llmDataUrl") or item.get("dataUrl") or "").strip()
            m = _DATA_IMAGE_URL_RE.match(raw_url) if raw_url else None
            if m:
                mime = m.group(1).lower()
                if mime == "image/jpg":
                    mime = "image/jpeg"
                b64_data = re.sub(r"\s+", "", m.group(2))
            else:
                raw_b64 = str(item.get("data") or "").strip()
                if raw_b64:
                    b64_data = re.sub(r"\s+", "", raw_b64)
                    if not mime:
                        mime = "image/png"
        if b64_data and mime.startswith("image/"):
            image_blocks.append({"type": "image", "data": b64_data, "mimeType": mime})
    if not image_blocks:
        return clean_prompt
    return [
        {"type": "text", "text": clean_prompt or "Проанализируй прикреплённое изображение."},
        *image_blocks,
    ]


def _extract_binary_image_files(attachment_images: list[dict[str, Any]] | None) -> dict[str, bytes]:
    """Извлекает бинарные файлы `{filename: bytes}` из нормализованных изображений для укладки в песочницу."""
    out: dict[str, bytes] = {}
    if not attachment_images:
        return out
    for idx, item in enumerate(attachment_images):
        if len(out) >= _MAX_BINARY_STAGED_FILES:
            break
        if not isinstance(item, dict):
            continue
        mime = str(item.get("mimeType") or "image/png").strip().lower()
        payload: bytes | None = None
        raw_bytes = item.get("rawBytes")
        if isinstance(raw_bytes, (bytes, bytearray)) and len(raw_bytes) > 0:
            payload = bytes(raw_bytes)
        else:
            raw_url = str(item.get("llmDataUrl") or item.get("dataUrl") or "").strip()
            m = _DATA_IMAGE_URL_RE.match(raw_url) if raw_url else None
            b64_str = ""
            if m:
                mime = m.group(1).lower()
                b64_str = re.sub(r"\s+", "", m.group(2))
            elif item.get("data"):
                b64_str = re.sub(r"\s+", "", str(item.get("data") or ""))
            if b64_str:
                try:
                    payload = base64.b64decode(b64_str, validate=True)
                except ValueError:
                    payload = None
        if not payload:
            continue
        ext = _MIME_TO_EXT.get(mime, "png")
        fname = str(item.get("name") or "").strip() or f"photo-{idx + 1}.{ext}"
        out[fname] = payload
    return out



_OFFICE_DELIVERABLE_EXTS = frozenset({"docx", "xlsx", "pptx", "pdf", "odt", "ods", "odp"})
_HELPER_SCRIPT_EXTS = frozenset({"py", "sh", "bash", "zsh", "js", "mjs", "cjs", "ts", "mts"})
_MAX_GENERATED_ARTIFACT_BYTES = 50 * 1024 * 1024
_IGNORED_WS_DIRS = frozenset({"__pycache__", "node_modules", ".venv", ".git", ".dsh_tmp"})


def snapshot_workspace_files(workspace: Path) -> dict[str, tuple[int, int]]:
    """Снимает mtime_ns и размер обычных нескрытых файлов рабочей директории (до глубины 2)."""
    out: dict[str, tuple[int, int]] = {}
    if not workspace.is_dir():
        return out
    try:
        ws_res = workspace.resolve()
    except OSError:
        return out

    def _walk(cur: Path, depth: int) -> None:
        if depth > 2 or len(out) >= 120:
            return
        try:
            entries = sorted(cur.iterdir(), key=lambda p: p.name)
        except OSError:
            return
        for entry in entries:
            if len(out) >= 120:
                return
            if entry.name.startswith(".") or entry.name in _IGNORED_WS_DIRS or entry.is_symlink():
                continue
            if entry.is_dir():
                _walk(entry, depth + 1)
                continue
            if not entry.is_file() or entry.suffix.lower() == ".pyc":
                continue
            try:
                resolved = entry.resolve()
                rel = resolved.relative_to(ws_res).as_posix()
                st = entry.stat()
            except (OSError, ValueError):
                continue
            out[rel] = (int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9))), int(st.st_size))

    _walk(ws_res, 0)
    return out


def collect_created_workspace_files(
    workspace: Path,
    before: dict[str, tuple[int, int]],
) -> list[dict[str, Any]]:
    """Собирает созданные или обновлённые за ход целевые файлы, отфильтровывая временные скрипты и мини-рендеры."""
    current = snapshot_workspace_files(workspace)
    try:
        ws_res = workspace.resolve()
    except OSError:
        return []

    changed: list[dict[str, Any]] = []
    for rel, meta in current.items():
        if before.get(rel) == meta:
            continue
        size_bytes = meta[1]
        if size_bytes <= 0 or size_bytes > _MAX_GENERATED_ARTIFACT_BYTES:
            continue
        abs_path = ws_res / rel
        if not abs_path.is_file():
            continue
        ext = _ext_from_file(abs_path.name)
        changed.append({
            "relPath": rel,
            "filename": abs_path.name,
            "absPath": str(abs_path),
            "ext": ext,
            "sizeBytes": size_bytes,
            "isRoot": "/" not in rel,
        })

    if not changed:
        return []

    has_deliverable = any(
        item["ext"] not in _HELPER_SCRIPT_EXTS and item["filename"].lower() != "manifest.json"
        for item in changed
    )
    has_office_or_pdf = any(item["ext"] in _OFFICE_DELIVERABLE_EXTS for item in changed)

    filtered: list[dict[str, Any]] = []
    for item in changed:
        ext = item["ext"]
        fname_low = item["filename"].lower()
        if has_deliverable and ext in _HELPER_SCRIPT_EXTS:
            continue
        if has_office_or_pdf and not item["isRoot"] and (fname_low == "manifest.json" or ext == "png"):
            continue
        filtered.append(item)

    if not filtered:
        filtered = changed

    filtered.sort(key=lambda it: (0 if it["isRoot"] else 1, it["relPath"].lower()))
    return [
        {
            "relPath": it["relPath"],
            "filename": it["filename"],
            "absPath": it["absPath"],
            "ext": it["ext"],
            "sizeBytes": it["sizeBytes"],
        }
        for it in filtered[:8]
    ]


