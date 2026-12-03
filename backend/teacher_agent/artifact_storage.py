"""Мост 30-дневного хранения сгенерированных ИИ-артефактов (PDF/PPTX/документы) в S3/OpenDAL."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
import logging
import math
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any

from ..media_storage import MediaStorageError, _run_sync

logger = logging.getLogger("vektor.ta.artifacts")

DEFAULT_ARTIFACTS_RETENTION_DAYS = 30

_RU_TO_LAT: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "h", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


def parse_utc_iso(raw: str | None) -> datetime | None:
    """Разбирает ISO-дату (Z / +00:00 / naive) и приводит к UTC."""
    txt = str(raw or "").strip()
    if not txt:
        return None
    if txt.endswith("Z"):
        txt = txt[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(txt)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_utc_iso(dt: datetime | None = None) -> str:
    """Форматирует UTC datetime в единый лексикографически сортируемый `YYYY-MM-DDTHH:MM:SSZ`."""
    cur = dt if dt is not None else datetime.now(timezone.utc)
    if cur.tzinfo is None:
        cur = cur.replace(tzinfo=timezone.utc)
    else:
        cur = cur.astimezone(timezone.utc)
    return cur.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_expires_at(
    created_at_iso: str | None = None,
    retention_days: int = DEFAULT_ARTIFACTS_RETENTION_DAYS,
) -> str:
    """Вычисляет UTC ISO-метку истечения срока хранения (`created_at + retention_days`)."""
    base_dt = parse_utc_iso(created_at_iso) or datetime.now(timezone.utc)
    days = max(1, int(retention_days or DEFAULT_ARTIFACTS_RETENTION_DAYS))
    exp_dt = base_dt + timedelta(days=days)
    return format_utc_iso(exp_dt)


def normalize_expires_at(
    expires_at_iso: str | None,
    *,
    created_at_iso: str | None = None,
    retention_days: int = DEFAULT_ARTIFACTS_RETENTION_DAYS,
) -> str:
    """Нормализует переданный `expires_at` к формату `...Z` или вычисляет от `created_at`."""
    if expires_at_iso is not None:
        clean = str(expires_at_iso).strip()
        if not clean:
            return ""
        parsed = parse_utc_iso(clean)
        if parsed is not None:
            return format_utc_iso(parsed)
        return clean
    return compute_expires_at(created_at_iso, retention_days)


def is_artifact_expired(doc: dict[str, Any] | None, *, now: datetime | None = None) -> bool:
    """Проверяет, истёк ли срок хранения артефакта (`expiredAt` или `expiresAt <= now`)."""
    if not doc or not isinstance(doc, dict):
        return False
    if str(doc.get("expiredAt") or "").strip():
        return True
    exp_dt = parse_utc_iso(doc.get("expiresAt"))
    if exp_dt is None:
        return False
    ref_now = now if now is not None else datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    else:
        ref_now = ref_now.astimezone(timezone.utc)
    return exp_dt <= ref_now


def compute_days_left(expires_at_iso: str | None, *, now: datetime | None = None) -> int | None:
    """Возвращает число оставшихся дней хранения (округление вверх, `>= 0`) или `None`."""
    exp_dt = parse_utc_iso(expires_at_iso)
    if exp_dt is None:
        return None
    ref_now = now if now is not None else datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    else:
        ref_now = ref_now.astimezone(timezone.utc)
    delta_sec = (exp_dt - ref_now).total_seconds()
    if delta_sec <= 0:
        return 0
    return int(math.ceil(delta_sec / 86400.0))


def _sanitize_ascii_token(raw: str, *, fallback: str = "item", max_len: int = 64) -> str:
    out: list[str] = []
    for ch in str(raw or "").strip():
        low = ch.lower()
        if low in _RU_TO_LAT:
            out.append(_RU_TO_LAT[low])
        elif ("a" <= low <= "z") or ("0" <= ch <= "9") or ch in "-_":
            out.append(ch)
        elif ch in " .":
            out.append("_")
    cleaned = _SAFE_SEGMENT_RE.sub("_", "".join(out)).strip("._-")
    return (cleaned[:max_len] or fallback)


def _sanitize_object_filename(raw_name: str, *, max_len: int = 80) -> str:
    base = Path(str(raw_name or "file.bin")).name
    if "." in base:
        stem, ext_raw = base.rsplit(".", 1)
        clean_ext = re.sub(r"[^A-Za-z0-9]", "", ext_raw.lower())[:12]
    else:
        stem, clean_ext = base, ""
    suffix = f".{clean_ext}" if clean_ext else ""
    stem_budget = max(8, max_len - len(suffix))
    clean_stem = _sanitize_ascii_token(stem, fallback="artifact", max_len=stem_budget)
    return f"{clean_stem}{suffix}"


def _normalize_kind_dir(kind: str) -> str:
    k = str(kind or "").strip().lower()
    if k in {"pdf", "pdfs"}:
        return "pdfs"
    if k in {"presentation", "presentations", "pptx"}:
        return "presentations"
    return "files"


def normalize_artifact_kind(kind: str) -> str:
    """Приводит тип артефакта к каноническому виду (`pdf`, `presentation`, `file`)."""
    k = str(kind or "").strip().lower()
    if k in {"pdf", "pdfs"}:
        return "pdf"
    if k in {"presentation", "presentations", "pptx"}:
        return "presentation"
    return "file"


def build_artifact_object_key(owner_id: str, kind: str, item_id: str, filename: str) -> str:
    """Формирует безопасный S3 object key: `ta-artifacts/{owner}/{kind_dir}/{id}-{filename}`."""
    safe_owner = _sanitize_ascii_token(owner_id, fallback="owner", max_len=64)
    kind_dir = _normalize_kind_dir(kind)
    safe_id = _sanitize_ascii_token(item_id, fallback="item", max_len=48)
    safe_name = _sanitize_object_filename(filename, max_len=80)
    return f"ta-artifacts/{safe_owner}/{kind_dir}/{safe_id}-{safe_name}"


class ArtifactStorageBridge:
    """Запись, потоковое чтение, локальный preview-кэш и очистка ИИ-артефактов через `MediaStorage`."""

    def __init__(
        self,
        media_storage: Any | None,
        *,
        cache_root: Path,
        bucket: str | None = None,
    ) -> None:
        self.media_storage = media_storage
        self.cache_root = Path(cache_root)
        self.s3_cache_dir = self.cache_root / "_s3_cache"
        self.preview_cache_dir = self.cache_root / "_preview_cache"
        cfg = getattr(media_storage, "cfg", None)
        resolved_bucket = (
            str(bucket or "").strip()
            or str(getattr(cfg, "s3_bucket_artifacts", "") or "").strip()
            or str(getattr(cfg, "s3_bucket_diplomas", "") or "").strip()
            or "diplomas-private"
        )
        self.bucket = resolved_bucket

    @property
    def driver(self) -> str:
        if self.media_storage is None:
            return "local"
        return str(getattr(self.media_storage, "driver", "local") or "local")

    def store_file_sync(
        self,
        *,
        owner_id: str,
        kind: str,
        item_id: str,
        filename: str,
        local_path: Path,
        content_type: str,
        remove_local: bool = True,
    ) -> dict[str, Any]:
        """Синхронно загружает локально сгенерированный файл в объектное хранилище (с fallback на диск)."""
        path_obj = Path(local_path)
        data = path_obj.read_bytes()
        size_bytes = len(data)
        if self.media_storage is None:
            return {
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": size_bytes,
                "filePath": str(path_obj),
            }

        key = build_artifact_object_key(owner_id, kind, item_id, filename)
        try:
            _run_sync(lambda: self.media_storage.put_object(self.bucket, key, data, content_type))
        except Exception as exc:
            logger.warning("Не удалось загрузить артефакт %s в хранилище, оставляем локально: %s", key, exc)
            return {
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": size_bytes,
                "filePath": str(path_obj),
            }

        if remove_local:
            try:
                path_obj.unlink(missing_ok=True)
            except OSError:
                pass
        return {
            "s3Bucket": self.bucket,
            "s3Key": key,
            "storageDriver": self.driver,
            "sizeBytes": size_bytes,
            "filePath": "",
        }

    async def store_file_async(
        self,
        *,
        owner_id: str,
        kind: str,
        item_id: str,
        filename: str,
        local_path: Path,
        content_type: str,
        remove_local: bool = True,
    ) -> dict[str, Any]:
        """Асинхронно загружает локальный файл в объектное хранилище (с fallback на диск)."""
        path_obj = Path(local_path)
        data = path_obj.read_bytes()
        size_bytes = len(data)
        if self.media_storage is None:
            return {
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": size_bytes,
                "filePath": str(path_obj),
            }

        key = build_artifact_object_key(owner_id, kind, item_id, filename)
        try:
            await self.media_storage.put_object(self.bucket, key, data, content_type)
        except Exception as exc:
            logger.warning("Не удалось асинхронно загрузить артефакт %s, оставляем локально: %s", key, exc)
            return {
                "s3Bucket": "",
                "s3Key": "",
                "storageDriver": "local",
                "sizeBytes": size_bytes,
                "filePath": str(path_obj),
            }

        if remove_local:
            try:
                path_obj.unlink(missing_ok=True)
            except OSError:
                pass
        return {
            "s3Bucket": self.bucket,
            "s3Key": key,
            "storageDriver": self.driver,
            "sizeBytes": size_bytes,
            "filePath": "",
        }

    async def store_bytes_async(
        self,
        *,
        owner_id: str,
        kind: str,
        item_id: str,
        filename: str,
        data: bytes,
        content_type: str,
        fallback_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Асинхронно сохраняет байты артефакта в хранилище или в `fallback_dir` при недоступности S3."""
        size_bytes = len(data)
        key = build_artifact_object_key(owner_id, kind, item_id, filename)
        if self.media_storage is not None:
            try:
                await self.media_storage.put_object(self.bucket, key, data, content_type)
                return {
                    "s3Bucket": self.bucket,
                    "s3Key": key,
                    "storageDriver": self.driver,
                    "sizeBytes": size_bytes,
                    "filePath": "",
                }
            except Exception as exc:
                logger.warning("Не удалось записать байты артефакта %s в хранилище: %s", key, exc)

        target_dir = Path(fallback_dir) if fallback_dir is not None else (self.cache_root / _normalize_kind_dir(kind))
        target_dir.mkdir(parents=True, exist_ok=True)
        safe_id = _sanitize_ascii_token(item_id, fallback="item", max_len=48)
        safe_name = _sanitize_object_filename(filename, max_len=80)
        local_path = target_dir / f"{safe_id}-{safe_name}"
        local_path.write_bytes(data)
        return {
            "s3Bucket": "",
            "s3Key": "",
            "storageDriver": "local",
            "sizeBytes": size_bytes,
            "filePath": str(local_path),
        }

    async def open_download_stream(self, doc: dict[str, Any]) -> tuple[bytes, AsyncIterator[bytes]]:
        """Открывает потоковое чтение объекта и предварительно считывает первый чанк."""
        bucket = str(doc.get("s3Bucket") or "").strip()
        key = str(doc.get("s3Key") or "").strip()
        if not bucket or not key or self.media_storage is None:
            raise FileNotFoundError("Объект не привязан к S3-хранилищу.")
        aiter = self.media_storage.iter_object(bucket, key)
        try:
            first_chunk = await anext(aiter)
        except StopAsyncIteration:
            first_chunk = b""
        except MediaStorageError as exc:
            if exc.status == 404 or exc.code == "media_not_found":
                raise FileNotFoundError(exc.message) from exc
            raise
        return first_chunk, aiter

    async def materialize_for_preview(self, doc: dict[str, Any], *, kind: str) -> Path:
        """Возвращает локальный файл для рендера предпросмотра (при необходимости выкачивая из S3)."""
        raw_fp = str(doc.get("filePath") or "").strip()
        if raw_fp:
            fp = Path(raw_fp)
            if fp.is_file():
                return fp

        bucket = str(doc.get("s3Bucket") or "").strip()
        key = str(doc.get("s3Key") or "").strip()
        if not bucket or not key or self.media_storage is None:
            raise FileNotFoundError("Файл отсутствует в хранилище.")

        norm_kind = normalize_artifact_kind(kind)
        safe_id = _sanitize_ascii_token(str(doc.get("id") or doc.get("pdfId") or doc.get("fileId") or "item"), fallback="item")
        safe_name = _sanitize_object_filename(str(doc.get("filename") or key.rsplit("/", 1)[-1] or "artifact.bin"))
        item_dir = self.s3_cache_dir / f"{norm_kind}_{safe_id}"
        target = item_dir / safe_name

        if not target.is_file():
            try:
                raw = await self.media_storage.get_object(bucket, key)
            except MediaStorageError as exc:
                if exc.status == 404 or exc.code == "media_not_found":
                    raise FileNotFoundError(exc.message) from exc
                raise
            item_dir.mkdir(parents=True, exist_ok=True)
            tmp_target = item_dir / f".tmp_{safe_id}_{os.getpid()}"
            tmp_target.write_bytes(raw)
            os.replace(tmp_target, target)

        return target

    async def delete_artifact_blob(
        self,
        doc: dict[str, Any],
        *,
        kind: str,
        allowed_root: Path | None = None,
    ) -> None:
        """Удаляет бинарник артефакта из S3/диска, а также временный cache и preview-страницы."""
        bucket = str(doc.get("s3Bucket") or "").strip()
        key = str(doc.get("s3Key") or "").strip()
        if bucket and key and self.media_storage is not None:
            try:
                await self.media_storage.delete_object(bucket, key)
            except MediaStorageError as exc:
                logger.warning("Ошибка удаления объекта %s/%s: %s", bucket, key, exc)

        raw_fp = str(doc.get("filePath") or "").strip()
        if raw_fp:
            try:
                fp = Path(raw_fp).resolve()
                roots = [self.cache_root.resolve()]
                if allowed_root is not None:
                    roots.append(Path(allowed_root).resolve())
                if fp.is_file() and any(fp.is_relative_to(r) for r in roots):
                    fp.unlink(missing_ok=True)
            except OSError:
                pass

        norm_kind = normalize_artifact_kind(kind)
        raw_id = str(doc.get("id") or doc.get("pdfId") or doc.get("fileId") or "").strip()
        if raw_id:
            safe_id_raw = "".join(ch for ch in raw_id if ch.isalnum() or ch in "-_") or "item"
            safe_id_tok = _sanitize_ascii_token(raw_id, fallback="item")
            candidates = {
                self.preview_cache_dir / f"{norm_kind}_{safe_id_raw}",
                self.preview_cache_dir / f"{norm_kind}_{safe_id_tok}",
                self.s3_cache_dir / f"{norm_kind}_{safe_id_raw}",
                self.s3_cache_dir / f"{norm_kind}_{safe_id_tok}",
            }
            for cdir in candidates:
                if cdir.exists():
                    shutil.rmtree(cdir, ignore_errors=True)

    def prune_preview_cache(self, *, max_age_hours: int = 24) -> int:
        """Удаляет устаревшие каталоги/файлы из временных кэшей `_preview_cache` и `_s3_cache`."""
        cutoff = time.time() - max(1, int(max_age_hours or 24)) * 3600.0
        removed = 0
        for root_dir in (self.preview_cache_dir, self.s3_cache_dir):
            if not root_dir.is_dir():
                continue
            try:
                entries = list(root_dir.iterdir())
            except OSError:
                continue
            for entry in entries:
                try:
                    latest_mtime = entry.stat().st_mtime
                    if entry.is_dir():
                        for sub in entry.rglob("*"):
                            try:
                                m = sub.stat().st_mtime
                                if m > latest_mtime:
                                    latest_mtime = m
                            except OSError:
                                pass
                    if latest_mtime < cutoff:
                        if entry.is_dir():
                            shutil.rmtree(entry, ignore_errors=True)
                        else:
                            entry.unlink(missing_ok=True)
                        removed += 1
                except OSError:
                    continue
        return removed


__all__ = [
    "DEFAULT_ARTIFACTS_RETENTION_DAYS",
    "ArtifactStorageBridge",
    "build_artifact_object_key",
    "compute_days_left",
    "compute_expires_at",
    "format_utc_iso",
    "is_artifact_expired",
    "normalize_artifact_kind",
    "normalize_expires_at",
    "parse_utc_iso",
]
