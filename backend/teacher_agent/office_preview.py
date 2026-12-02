"""Рендеринг и дисковый кеш предпросмотра слайдов/страниц через deepseek_harness.office."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import threading
from typing import Any
import uuid

from deepseek_harness.errors import SdkProtocolError
from deepseek_harness.office import OfficeError, render_images

PREVIEWABLE_OFFICE_EXTS = frozenset({
    ".pptx",
    ".ppt",
    ".pdf",
    ".docx",
    ".doc",
    ".xlsx",
    ".xls",
})

_DEFAULT_DPI = 160
_DEFAULT_MAX_PAGES = 24
_DEFAULT_MAX_DIMENSION = 4096
_DEFAULT_MAX_PIXELS = 16_000_000
_MANIFEST_NAME = "preview_manifest.json"

_LOCKS_GUARD = threading.Lock()
_CACHE_LOCKS: dict[Path, threading.Lock] = {}


def _lock_for_dir(cache_dir: Path) -> threading.Lock:
    key = cache_dir.resolve()
    with _LOCKS_GUARD:
        lock = _CACHE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CACHE_LOCKS[key] = lock
        return lock


def is_previewable_office_file(filename_or_path: str | Path) -> bool:
    """Возвращает True, если расширение файла поддерживается для рендера страниц/слайдов."""
    ext = Path(str(filename_or_path or "")).suffix.lower()
    return ext in PREVIEWABLE_OFFICE_EXTS


class OfficePreviewError(RuntimeError):
    """Ошибка рендера страниц документа в PNG-превью."""


def _load_valid_cached_manifest(
    cache_dir: Path,
    *,
    source_mtime_ns: int,
    source_size: int,
    dpi: int,
    max_pages: int,
) -> dict[str, Any] | None:
    manifest_path = cache_dir / _MANIFEST_NAME
    if not manifest_path.is_file():
        return None
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    if (
        payload.get("sourceMtimeNs") != source_mtime_ns
        or payload.get("sourceSizeBytes") != source_size
        or payload.get("dpi") != dpi
        or payload.get("maxPages") != max_pages
    ):
        return None
    pages = payload.get("pages")
    if not isinstance(pages, list) or not pages:
        return None
    base_resolved = cache_dir.resolve()
    for item in pages:
        if not isinstance(item, dict):
            return None
        fname = str(item.get("filename") or "").strip()
        if not fname or "/" in fname or "\\" in fname or fname in {".", ".."}:
            return None
        target = (cache_dir / fname).resolve()
        if target.parent != base_resolved or not target.is_file():
            return None
    return payload


def render_document_preview(
    source_path: str | Path,
    cache_dir: str | Path,
    *,
    dpi: int = _DEFAULT_DPI,
    max_pages: int = _DEFAULT_MAX_PAGES,
    max_dimension: int = _DEFAULT_MAX_DIMENSION,
    max_pixels: int = _DEFAULT_MAX_PIXELS,
) -> dict[str, Any]:
    """Рендерит PPTX/PDF/DOCX/XLSX в PNG-страницы и кеширует результат в cache_dir."""
    src = Path(source_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Файл не найден: {src}")
    if not is_previewable_office_file(src):
        raise ValueError(f"Формат файла {src.suffix or 'без расширения'} не поддерживает предпросмотр.")

    target_dir = Path(cache_dir).resolve()
    target_dir.parent.mkdir(parents=True, exist_ok=True)
    lock = _lock_for_dir(target_dir)

    with lock:
        stat = src.stat()
        cached = _load_valid_cached_manifest(
            target_dir,
            source_mtime_ns=stat.st_mtime_ns,
            source_size=stat.st_size,
            dpi=dpi,
            max_pages=max_pages,
        )
        if cached is not None:
            return {
                "pageCount": int(cached.get("pageCount") or len(cached["pages"])),
                "totalPages": int(cached.get("totalPages") or len(cached["pages"])),
                "backend": str(cached.get("backend") or ""),
                "rasterEngine": str(cached.get("rasterEngine") or ""),
                "cached": True,
                "pages": [
                    {
                        "index": int(p["index"]),
                        "page": int(p["page"]),
                        "filename": str(p["filename"]),
                        "width": int(p["width"]),
                        "height": int(p["height"]),
                        "byteLength": int(p["byteLength"]),
                    }
                    for p in cached["pages"]
                ],
            }

        # render_images() требует несуществующий каталог — рендерим во временный sibling-каталог.
        tmp_dir = target_dir.parent / f".{target_dir.name}.tmp-{uuid.uuid4().hex[:8]}"
        backup_dir = target_dir.parent / f".{target_dir.name}.old-{uuid.uuid4().hex[:8]}"
        try:
            try:
                result = render_images(
                    src,
                    tmp_dir,
                    dpi=dpi,
                    max_pages=max_pages,
                    max_pixels=max_pixels,
                    max_dimension=max_dimension,
                )
            except (OfficeError, SdkProtocolError) as exc:
                raise OfficePreviewError(str(exc)) from exc

            pages_meta = [
                {
                    "index": int(img.index),
                    "page": int(img.page),
                    "filename": img.path.name,
                    "width": int(img.width),
                    "height": int(img.height),
                    "byteLength": int(img.byte_length),
                }
                for img in result.images
            ]
            manifest = {
                "pageCount": len(pages_meta),
                "totalPages": int(result.page_count),
                "backend": str(result.backend),
                "rasterEngine": str(result.raster_engine),
                "dpi": dpi,
                "maxPages": max_pages,
                "sourceMtimeNs": stat.st_mtime_ns,
                "sourceSizeBytes": stat.st_size,
                "pages": pages_meta,
            }
            (tmp_dir / _MANIFEST_NAME).write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

            if target_dir.exists():
                target_dir.replace(backup_dir)
            tmp_dir.replace(target_dir)
        finally:
            if tmp_dir.exists():
                shutil.rmtree(tmp_dir, ignore_errors=True)
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)

        return {
            "pageCount": len(pages_meta),
            "totalPages": int(manifest["totalPages"]),
            "backend": manifest["backend"],
            "rasterEngine": manifest["rasterEngine"],
            "cached": False,
            "pages": pages_meta,
        }


def get_preview_page_path(cache_dir: str | Path, page: int) -> Path:
    """Возвращает безопасный путь к PNG-файлу страницы предпросмотра (нумерация 1-based)."""
    if page < 1:
        raise ValueError("Номер страницы должен быть >= 1.")
    target_dir = Path(cache_dir).resolve()
    manifest_path = target_dir / _MANIFEST_NAME
    if not manifest_path.is_file():
        raise FileNotFoundError("Предпросмотр ещё не подготовлен.")
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    pages = payload.get("pages") if isinstance(payload, dict) else None
    if not isinstance(pages, list) or page > len(pages):
        raise IndexError(f"Страница {page} не найдена.")
    entry = pages[page - 1]
    fname = str(entry.get("filename") or "").strip() if isinstance(entry, dict) else ""
    if not fname or "/" in fname or "\\" in fname:
        raise FileNotFoundError("Файл страницы предпросмотра повреждён.")
    resolved = (target_dir / fname).resolve()
    if resolved.parent != target_dir or not resolved.is_file():
        raise FileNotFoundError("PNG-файл страницы отсутствует на диске.")
    return resolved


__all__ = [
    "OfficePreviewError",
    "PREVIEWABLE_OFFICE_EXTS",
    "get_preview_page_path",
    "is_previewable_office_file",
    "render_document_preview",
]
