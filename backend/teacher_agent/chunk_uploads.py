"""Zero-copy параллельный и возобновляемый загрузчик крупных файлов до 5 ГБ.

Пишет сырые бинарные фрагменты напрямую по смещению через `os.pwrite` в предварительно
аллоцированный `.part`-файл и финализирует загрузку мгновенной атомарной операцией `os.replace`.
Независимые маркеры `chunks/{idx}.ok` обеспечивают работу без блокировок при нескольких
воркерах `uvicorn --workers N`.
"""

from __future__ import annotations

import asyncio
import hashlib
import math
import os
from pathlib import Path
import re
import shutil
import time
from typing import Any, AsyncIterator, Callable
import uuid

from fastapi import HTTPException

from .. import fast_json as json

from ..media_storage import MediaValidationError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024 * 1024  # 5 ГиБ
DEFAULT_USER_STORAGE_QUOTA_BYTES = 10 * 1024 * 1024 * 1024  # 10 ГиБ на пользователя по умолчанию
MIN_CHUNK_BYTES = 64 * 1024  # 64 КиБ (для мелких загрузок и быстрых тестов)
MAX_CHUNK_BYTES = 32 * 1024 * 1024  # 32 МиБ
MAX_CHUNKS_PER_SESSION = 10000
PWRITE_FLUSH_BYTES = 2 * 1024 * 1024  # 2 МиБ пакетная запись через to_thread
SESSION_TTL_SECONDS = 24 * 3600
_PRUNE_INTERVAL_SECONDS = 600
UPLOAD_ID_RE = re.compile(r"^[a-f0-9]{20,32}$")
TUS_ID_RE = re.compile(r"^[A-Za-z0-9._-]{4,128}$")
ENGINE_NAME = "pwrite-parallel-v1"
RUSTUS_ENGINE_NAME = "rustus-tus-v1"
ANY_FILE_SCOPES = frozenset({"material", "homework"})


def get_user_storage_quota_bytes() -> int:
    """Возвращает квоту дискового хранилища на пользователя из env (по умолчанию 10 ГиБ)."""
    raw = os.environ.get("TA_USER_STORAGE_QUOTA_BYTES", "").strip()
    if raw:
        try:
            val = int(raw)
            if val > 0:
                return val
        except ValueError:
            pass
    return DEFAULT_USER_STORAGE_QUOTA_BYTES


def get_upload_runtime_config() -> dict[str, Any]:
    """Возвращает активный режим потоковой загрузки: локальный pwrite-parallel-v1 или продакшен-Rustus TUS."""
    pub_url = os.environ.get("RUSTUS_PUBLIC_URL", "").strip().rstrip("/")
    tus_enabled = bool(pub_url)
    return {
        "ok": True,
        "tusEnabled": tus_enabled,
        "defaultEngine": RUSTUS_ENGINE_NAME if tus_enabled else ENGINE_NAME,
        "tusEndpoint": pub_url,
        "maxBytes": MAX_UPLOAD_BYTES,
        "userQuotaBytes": get_user_storage_quota_bytes(),
        "tusChunkBytes": 8 * 1024 * 1024,
    }

_last_prune_ts = 0.0


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _write_text_atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + f".{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _pwrite_all(fd: int, data: bytes, offset: int) -> None:
    """Надёжно записывает буфер по точному смещению без изменения файлового курсора."""
    view = memoryview(data)
    written = 0
    total = len(view)
    while written < total:
        n = os.pwrite(fd, view[written:], offset + written)
        if n <= 0:
            raise OSError("os.pwrite returned 0 bytes")
        written += n


def choose_chunk_size(size_bytes: int, requested: int | None = None) -> int:
    """Подбирает оптимальный размер чанка под размер файла (от 64 КиБ до 32 МиБ)."""
    if requested is not None and requested > 0:
        chunk = max(MIN_CHUNK_BYTES, min(MAX_CHUNK_BYTES, int(requested)))
    elif size_bytes <= 32 * 1024 * 1024:
        chunk = 4 * 1024 * 1024
    elif size_bytes <= 512 * 1024 * 1024:
        chunk = 8 * 1024 * 1024
    else:
        chunk = 16 * 1024 * 1024

    total = math.ceil(size_bytes / chunk) if size_bytes > 0 else 1
    if total > MAX_CHUNKS_PER_SESSION:
        min_needed = math.ceil(size_bytes / MAX_CHUNKS_PER_SESSION)
        chunk = max(chunk, ((min_needed + MIN_CHUNK_BYTES - 1) // MIN_CHUNK_BYTES) * MIN_CHUNK_BYTES)
        chunk = min(MAX_CHUNK_BYTES, chunk)
    return chunk


def expected_chunk_length(size_bytes: int, chunk_size: int, chunk_index: int) -> int:
    """Возвращает точную длину чанка chunk_index и проверяет границы."""
    total_chunks = math.ceil(size_bytes / chunk_size)
    if chunk_index < 0 or chunk_index >= total_chunks:
        raise HTTPException(status_code=400, detail="Некорректный индекс фрагмента файла.")
    offset = chunk_index * chunk_size
    return min(chunk_size, size_bytes - offset)


class ChunkUploadManager:
    """Управляет сессиями потоковой записи чанков на диск."""

    def __init__(self, files_dir: Path) -> None:
        self.files_dir = Path(files_dir)
        self.staging_root = self.files_dir / ".uploads"
        self.fp_dir = self.staging_root / "fp"
        self.quotas_dir = self.files_dir / ".quotas"

    def _ensure_dirs(self) -> None:
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True)
        self.fp_dir.mkdir(parents=True, exist_ok=True)
        self.quotas_dir.mkdir(parents=True, exist_ok=True)

    def _owner_quota_path(self, owner_id: str) -> Path:
        owner_hash = hashlib.sha256(str(owner_id).encode("utf-8", errors="ignore")).hexdigest()[:24]
        return self.quotas_dir / f"{owner_hash}.json"

    def get_owner_used_bytes(self, owner_id: str) -> int:
        """Возвращает суммарный занятый объём (загруженные файлы + активные staging-сессии) для владельца."""
        total = 0
        q_path = self._owner_quota_path(owner_id)
        if q_path.is_file():
            try:
                data = json.loads(q_path.read_text(encoding="utf-8"))
                files_map = data.get("files") if isinstance(data, dict) else {}
                if isinstance(files_map, dict):
                    media_dir = self.files_dir.parent / "course_media"
                    for fname, entry in files_map.items():
                        if isinstance(entry, dict):
                            size_val = int(entry.get("size") or 0)
                            storage_kind = str(entry.get("storage") or "disk").lower()
                        else:
                            size_val = int(entry or 0)
                            storage_kind = "disk"
                        if size_val <= 0:
                            continue
                        if storage_kind == "s3":
                            total += size_val
                        elif (self.files_dir / fname).is_file() or (media_dir / fname).is_file():
                            total += size_val
            except Exception:
                pass

        if self.staging_root.is_dir():
            now = time.time()
            cutoff = now - SESSION_TTL_SECONDS
            target_owner = str(owner_id)
            for entry in self.staging_root.iterdir():
                if not entry.is_dir() or not entry.name.startswith("up-"):
                    continue
                meta_path = entry / "meta.json"
                if not meta_path.is_file():
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if str(meta.get("ownerId") or "") != target_owner:
                        continue
                    created_at = float(meta.get("createdAt") or meta_path.stat().st_mtime)
                    if created_at < cutoff:
                        continue
                    total += max(0, int(meta.get("sizeBytes") or 0))
                except Exception:
                    continue
        return total

    def check_storage_quota(self, owner_id: str, incoming_bytes: int) -> None:
        """Проверяет, не превысит ли загрузка квоту дискового хранилища владельца."""
        add_bytes = max(0, int(incoming_bytes or 0))
        if add_bytes <= 0:
            return
        quota = get_user_storage_quota_bytes()
        used = self.get_owner_used_bytes(owner_id)
        if used + add_bytes > quota:
            raise HTTPException(
                status_code=413,
                detail={
                    "code": "storage_quota_exceeded",
                    "message": "Превышена квота дискового хранилища аккаунта.",
                },
            )

    def record_owner_upload(
        self,
        owner_id: str,
        filename: str,
        size_bytes: int,
        *,
        storage: str = "disk",
    ) -> None:
        """Фиксирует загруженный файл в квоте владельца."""
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.quotas_dir.mkdir(parents=True, exist_ok=True)
        q_path = self._owner_quota_path(owner_id)
        data: dict[str, Any] = {}
        if q_path.is_file():
            try:
                loaded = json.loads(q_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except Exception:
                data = {}
        files_map = data.get("files") if isinstance(data.get("files"), dict) else {}
        files_map[str(filename)] = {
            "size": max(0, int(size_bytes or 0)),
            "storage": str(storage or "disk"),
        }
        _write_json_atomic(q_path, {"ownerId": str(owner_id), "files": files_map})

    def _session_dir(self, upload_id: str) -> Path:
        if not UPLOAD_ID_RE.match(upload_id or ""):
            raise HTTPException(status_code=404, detail="Сессия загрузки не найдена.")
        return self.staging_root / f"up-{upload_id}"

    @staticmethod
    def _fp_key(owner_id: str, scope: str, size_bytes: int, orig_name: str, fingerprint: str) -> str:
        raw = f"{owner_id}|{scope}|{size_bytes}|{orig_name}|{fingerprint}".encode("utf-8", errors="ignore")
        return hashlib.sha256(raw).hexdigest()[:32]

    def _load_meta(self, owner_id: str, upload_id: str) -> tuple[Path, dict[str, Any]]:
        sdir = self._session_dir(upload_id)
        meta_path = sdir / "meta.json"
        if not meta_path.is_file():
            raise HTTPException(status_code=404, detail="Сессия загрузки не найдена.")
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=404, detail="Метаданные сессии загрузки повреждены.") from exc
        if str(meta.get("ownerId") or "") != str(owner_id):
            raise HTTPException(status_code=404, detail="Сессия загрузки не найдена.")
        return sdir, meta

    @staticmethod
    def _scan_uploaded_chunks(sdir: Path, total_chunks: int, chunk_size: int, size_bytes: int) -> tuple[list[int], int]:
        chunks_dir = sdir / "chunks"
        if not chunks_dir.is_dir():
            return [], 0
        indices: list[int] = []
        uploaded_bytes = 0
        for p in chunks_dir.iterdir():
            name = p.name
            if not name.endswith(".ok"):
                continue
            stem = name[:-3]
            if not stem.isdigit():
                continue
            idx = int(stem)
            if 0 <= idx < total_chunks:
                indices.append(idx)
                offset = idx * chunk_size
                uploaded_bytes += min(chunk_size, max(0, size_bytes - offset))
        indices.sort()
        return indices, min(uploaded_bytes, size_bytes)

    def _cleanup_session(self, sdir: Path, meta: dict[str, Any] | None = None) -> None:
        if meta:
            fp_hash = str(meta.get("fpHash") or "").strip()
            if fp_hash:
                fp_file = self.fp_dir / f"{fp_hash}.txt"
                try:
                    if fp_file.is_file() and fp_file.read_text(encoding="utf-8").strip() == str(meta.get("uploadId") or ""):
                        fp_file.unlink(missing_ok=True)
                except OSError:
                    pass
        shutil.rmtree(sdir, ignore_errors=True)

    def prune_stale_sessions(self, force: bool = False) -> None:
        global _last_prune_ts
        now = time.time()
        if not force and (now - _last_prune_ts) < _PRUNE_INTERVAL_SECONDS:
            return
        _last_prune_ts = now
        if not self.staging_root.is_dir():
            return
        cutoff = now - SESSION_TTL_SECONDS
        for entry in self.staging_root.iterdir():
            if not entry.is_dir() or not entry.name.startswith("up-"):
                continue
            meta_path = entry / "meta.json"
            try:
                if meta_path.is_file():
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    created_at = float(meta.get("createdAt") or meta_path.stat().st_mtime)
                    if created_at < cutoff:
                        self._cleanup_session(entry, meta)
                elif entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            except Exception:
                continue

    def init_session(
        self,
        *,
        owner_id: str,
        filename: str,
        size_bytes: int,
        scope: str,
        requested_chunk_size: int | None,
        fingerprint: str,
        blocked_exts: frozenset[str],
    ) -> dict[str, Any]:
        if size_bytes <= 0:
            raise HTTPException(status_code=400, detail="Пустой файл загрузить нельзя.")
        if size_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 5 ГБ).")

        orig_base = Path(str(filename or "file.bin")).name.strip()
        orig_name = (orig_base or "file.bin")[:180]
        raw_ext = Path(orig_name).suffix.lstrip(".").lower()
        ext = re.sub(r"[^a-z0-9]", "", raw_ext)[:10] or "bin"
        clean_scope = (scope or "material").strip()[:24] or "material"
        if clean_scope not in ANY_FILE_SCOPES and ext in blocked_exts:
            raise HTTPException(status_code=400, detail="Запрещено загружать исполняемые файлы.")

        self._ensure_dirs()
        self.prune_stale_sessions()

        fp_clean = str(fingerprint or "").strip()[:200]
        fp_hash = self._fp_key(owner_id, clean_scope, size_bytes, orig_name, fp_clean) if fp_clean else ""
        if fp_hash:
            fp_path = self.fp_dir / f"{fp_hash}.txt"
            if fp_path.is_file():
                try:
                    existing_id = fp_path.read_text(encoding="utf-8").strip()
                    sdir, meta = self._load_meta(owner_id, existing_id)
                    part_path = sdir / "data.part"
                    now = time.time()
                    if (
                        float(meta.get("createdAt") or 0) >= now - SESSION_TTL_SECONDS
                        and int(meta.get("sizeBytes") or 0) == size_bytes
                        and str(meta.get("scope") or "") == clean_scope
                        and str(meta.get("originalName") or "") == orig_name
                        and part_path.is_file()
                        and part_path.stat().st_size == size_bytes
                    ):
                        csize = int(meta["chunkSize"])
                        tchunks = int(meta["totalChunks"])
                        uploaded, uploaded_bytes = self._scan_uploaded_chunks(sdir, tchunks, csize, size_bytes)
                        return {
                            "ok": True,
                            "uploadId": existing_id,
                            "chunkSize": csize,
                            "totalChunks": tchunks,
                            "uploadedChunks": uploaded,
                            "uploadedBytes": uploaded_bytes,
                            "maxBytes": MAX_UPLOAD_BYTES,
                            "resumed": True,
                            "engine": ENGINE_NAME,
                        }
                except HTTPException:
                    pass
                except Exception:
                    pass

        self.check_storage_quota(owner_id, size_bytes)
        chunk_size = choose_chunk_size(size_bytes, requested_chunk_size)
        total_chunks = math.ceil(size_bytes / chunk_size)
        upload_id = uuid.uuid4().hex[:24]
        sdir = self._session_dir(upload_id)
        (sdir / "chunks").mkdir(parents=True, exist_ok=True)

        part_path = sdir / "data.part"
        fd = os.open(str(part_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
        try:
            os.ftruncate(fd, size_bytes)
        finally:
            os.close(fd)

        meta = {
            "uploadId": upload_id,
            "ownerId": str(owner_id),
            "scope": clean_scope,
            "originalName": orig_name,
            "ext": ext,
            "sizeBytes": int(size_bytes),
            "chunkSize": int(chunk_size),
            "totalChunks": int(total_chunks),
            "fpHash": fp_hash,
            "createdAt": time.time(),
        }
        _write_json_atomic(sdir / "meta.json", meta)
        if fp_hash:
            _write_text_atomic(self.fp_dir / f"{fp_hash}.txt", upload_id)

        return {
            "ok": True,
            "uploadId": upload_id,
            "chunkSize": chunk_size,
            "totalChunks": total_chunks,
            "uploadedChunks": [],
            "uploadedBytes": 0,
            "maxBytes": MAX_UPLOAD_BYTES,
            "resumed": False,
            "engine": ENGINE_NAME,
        }

    def get_status(self, *, owner_id: str, upload_id: str) -> dict[str, Any]:
        sdir, meta = self._load_meta(owner_id, upload_id)
        size_bytes = int(meta["sizeBytes"])
        chunk_size = int(meta["chunkSize"])
        total_chunks = int(meta["totalChunks"])
        uploaded, uploaded_bytes = self._scan_uploaded_chunks(sdir, total_chunks, chunk_size, size_bytes)
        pct = min(100, round((uploaded_bytes / size_bytes) * 100)) if size_bytes > 0 else 100
        return {
            "ok": True,
            "uploadId": upload_id,
            "sizeBytes": size_bytes,
            "chunkSize": chunk_size,
            "totalChunks": total_chunks,
            "uploadedChunks": uploaded,
            "completedChunks": len(uploaded),
            "uploadedBytes": uploaded_bytes,
            "progressPct": pct,
            "engine": ENGINE_NAME,
        }

    async def write_chunk_stream(
        self,
        *,
        owner_id: str,
        upload_id: str,
        chunk_index: int,
        stream_iter: AsyncIterator[bytes],
        expected_sha256: str = "",
    ) -> dict[str, Any]:
        sdir, meta = self._load_meta(owner_id, upload_id)
        size_bytes = int(meta["sizeBytes"])
        chunk_size = int(meta["chunkSize"])
        total_chunks = int(meta["totalChunks"])
        expected_len = expected_chunk_length(size_bytes, chunk_size, chunk_index)
        part_path = sdir / "data.part"
        if not part_path.is_file():
            raise HTTPException(status_code=404, detail="Буфер загрузки не найден.")

        sha_expected = str(expected_sha256 or "").strip().lower()
        hasher = hashlib.sha256() if sha_expected else None

        base_offset = chunk_index * chunk_size
        cur_offset = base_offset
        total_received = 0
        buf = bytearray()

        fd = os.open(str(part_path), os.O_WRONLY)
        try:
            async for piece in stream_iter:
                if not piece:
                    continue
                total_received += len(piece)
                if total_received > expected_len:
                    raise HTTPException(status_code=400, detail="Размер фрагмента превышает ожидаемый.")
                if hasher is not None:
                    hasher.update(piece)
                buf.extend(piece)
                if len(buf) >= PWRITE_FLUSH_BYTES:
                    chunk_bytes = bytes(buf)
                    buf.clear()
                    await asyncio.to_thread(_pwrite_all, fd, chunk_bytes, cur_offset)
                    cur_offset += len(chunk_bytes)
            if buf:
                chunk_bytes = bytes(buf)
                buf.clear()
                await asyncio.to_thread(_pwrite_all, fd, chunk_bytes, cur_offset)
        finally:
            os.close(fd)

        if total_received != expected_len:
            raise HTTPException(
                status_code=400,
                detail=f"Неполный фрагмент: получено {total_received} из {expected_len} байт.",
            )

        if hasher is not None and hasher.hexdigest().lower() != sha_expected:
            raise HTTPException(status_code=400, detail="Контрольная сумма фрагмента не совпала.")

        ok_path = sdir / "chunks" / f"{chunk_index}.ok"
        _write_text_atomic(ok_path, str(total_received))

        uploaded, uploaded_bytes = self._scan_uploaded_chunks(sdir, total_chunks, chunk_size, size_bytes)
        pct = min(99, round((uploaded_bytes / size_bytes) * 100)) if size_bytes > 0 else 99
        return {
            "ok": True,
            "uploadId": upload_id,
            "chunkIndex": chunk_index,
            "chunkBytes": total_received,
            "completedChunks": len(uploaded),
            "totalChunks": total_chunks,
            "uploadedBytes": uploaded_bytes,
            "progressPct": pct,
        }

    def complete_session(
        self,
        *,
        owner_id: str,
        upload_id: str,
        ext_to_mime: dict[str, str],
        validate_media_fn: Callable[..., tuple[str, str]],
    ) -> dict[str, Any]:
        sdir, meta = self._load_meta(owner_id, upload_id)
        size_bytes = int(meta["sizeBytes"])
        total_chunks = int(meta["totalChunks"])
        scope = str(meta.get("scope") or "material")
        orig_name = str(meta.get("originalName") or "file.bin")
        ext = str(meta.get("ext") or "bin")

        chunks_dir = sdir / "chunks"
        missing = [i for i in range(total_chunks) if not (chunks_dir / f"{i}.ok").is_file()]
        if missing:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Загружены не все фрагменты файла.",
                    "missingChunks": missing[:64],
                },
            )

        part_path = sdir / "data.part"
        if not part_path.is_file() or part_path.stat().st_size != size_bytes:
            raise HTTPException(status_code=409, detail="Размер собранного файла не совпадает с заявленным.")

        uid_hex = uuid.uuid4().hex[:14]
        stored_name = f"doc-{uid_hex}.{ext}"
        final_path = self.files_dir / stored_name

        is_image = scope not in ANY_FILE_SCOPES and ext in ext_to_mime
        if is_image and size_bytes <= 20 * 1024 * 1024:
            try:
                _mime, det_ext = validate_media_fn(
                    part_path.read_bytes(), allow_pdf=False, max_bytes=20 * 1024 * 1024
                )
                if det_ext in ext_to_mime and det_ext != ext:
                    ext = det_ext
                    stored_name = f"doc-{uid_hex}.{ext}"
                    final_path = self.files_dir / stored_name
            except MediaValidationError as exc:
                self._cleanup_session(sdir, meta)
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Мгновенная O(1) финализация перемещением без перекопирования гигабайтов
        os.replace(part_path, final_path)
        self.record_owner_upload(owner_id, stored_name, size_bytes)
        elapsed_ms = max(1, round((time.time() - float(meta.get("createdAt") or time.time())) * 1000))
        self._cleanup_session(sdir, meta)

        return {
            "ok": True,
            "url": f"/api/teacher-agent/files/{stored_name}",
            "filename": stored_name,
            "originalName": orig_name,
            "ext": ext,
            "sizeBytes": size_bytes,
            "maxBytes": MAX_UPLOAD_BYTES,
            "isImage": is_image,
            "engine": ENGINE_NAME,
            "elapsedMs": elapsed_ms,
        }

    def abort_session(self, *, owner_id: str, upload_id: str) -> dict[str, Any]:
        sdir, meta = self._load_meta(owner_id, upload_id)
        self._cleanup_session(sdir, meta)
        return {"ok": True, "aborted": True, "uploadId": upload_id}

    @property
    def tus_registry_dir(self) -> Path:
        return self.files_dir / ".tus_registry"

    def _tus_record_path(self, tus_id: str) -> Path:
        if not TUS_ID_RE.match(str(tus_id or "")):
            raise HTTPException(status_code=404, detail="TUS-загрузка не найдена.")
        return self.tus_registry_dir / f"{tus_id}.json"

    def validate_tus_pre_create(
        self,
        *,
        filename: str,
        size_bytes: int,
        scope: str,
        blocked_exts: frozenset[str],
        owner_id: str = "",
    ) -> dict[str, Any]:
        """Валидирует метаданные pre-create хука от Rustus (лимит 5 ГБ и защита исполняемых файлов)."""
        if size_bytes <= 0:
            raise HTTPException(status_code=400, detail="Пустой файл загрузить нельзя.")
        if size_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 5 ГБ).")
        if owner_id:
            self.check_storage_quota(owner_id, size_bytes)
        orig_base = Path(str(filename or "file.bin")).name.strip()
        orig_name = (orig_base or "file.bin")[:180]
        raw_ext = Path(orig_name).suffix.lstrip(".").lower()
        ext = re.sub(r"[^a-z0-9]", "", raw_ext)[:10] or "bin"
        clean_scope = (scope or "material").strip()[:24] or "material"
        if clean_scope not in ANY_FILE_SCOPES and ext in blocked_exts:
            raise HTTPException(status_code=400, detail="Запрещено загружать исполняемые файлы.")
        return {"ok": True, "originalName": orig_name, "ext": ext, "scope": clean_scope}

    def finalize_tus_upload(
        self,
        *,
        tus_id: str,
        owner_id: str,
        filename: str,
        size_bytes: int,
        scope: str,
        storage: str,
        source_path: str,
        s3_key: str,
        s3_public_base_url: str,
        ext_to_mime: dict[str, str],
        validate_media_fn: Callable[..., tuple[str, str]],
    ) -> dict[str, Any]:
        """Финализирует TUS-загрузку Rustus (O(1) перемещение с тома или S3-ссылка) и регистрирует результат."""
        rec_path = self._tus_record_path(tus_id)
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.tus_registry_dir.mkdir(parents=True, exist_ok=True)

        orig_base = Path(str(filename or "file.bin")).name.strip()
        orig_name = (orig_base or "file.bin")[:180]
        raw_ext = Path(orig_name).suffix.lstrip(".").lower()
        ext = re.sub(r"[^a-z0-9]", "", raw_ext)[:10] or "bin"
        clean_scope = (scope or "material").strip()[:24] or "material"
        is_image = clean_scope not in ANY_FILE_SCOPES and ext in ext_to_mime

        storage_low = str(storage or "").strip().lower()
        s3_base = str(s3_public_base_url or "").strip().rstrip("/")
        clean_s3_key = str(s3_key or "").strip().lstrip("/")
        if s3_base and (clean_s3_key or "s3" in storage_low):
            key_part = clean_s3_key or tus_id
            payload: dict[str, Any] = {
                "ok": True,
                "url": f"{s3_base}/{key_part}",
                "filename": Path(key_part).name or tus_id,
                "originalName": orig_name,
                "ext": ext,
                "sizeBytes": int(size_bytes),
                "maxBytes": MAX_UPLOAD_BYTES,
                "isImage": is_image,
                "engine": RUSTUS_ENGINE_NAME,
                "storage": "s3",
            }
            self.record_owner_upload(owner_id, payload["filename"], int(size_bytes), storage="s3")
            _write_json_atomic(rec_path, {"ownerId": str(owner_id), "result": payload})
            return payload

        raw_src = str(source_path or "").strip()
        if not raw_src:
            raise HTTPException(status_code=400, detail="Rustus не передал путь к загруженному файлу.")

        allowed_roots = [self.files_dir.resolve()]
        env_data_dir = os.environ.get("RUSTUS_DATA_DIR", "").strip()
        if env_data_dir:
            allowed_roots.append(Path(env_data_dir).resolve())

        src_path = Path(raw_src).resolve()
        if not any(src_path.is_relative_to(root) for root in allowed_roots) or not src_path.is_file():
            raise HTTPException(status_code=400, detail="Некорректный или недоступный путь файла Rustus.")

        actual_size = int(src_path.stat().st_size)
        if actual_size <= 0 or actual_size > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=400, detail="Недопустимый размер загруженного файла.")

        uid_hex = uuid.uuid4().hex[:14]
        stored_name = f"doc-{uid_hex}.{ext}"
        final_path = self.files_dir / stored_name

        if is_image and actual_size <= 20 * 1024 * 1024:
            try:
                _mime, det_ext = validate_media_fn(
                    src_path.read_bytes(), allow_pdf=False, max_bytes=20 * 1024 * 1024
                )
                if det_ext in ext_to_mime and det_ext != ext:
                    ext = det_ext
                    stored_name = f"doc-{uid_hex}.{ext}"
                    final_path = self.files_dir / stored_name
            except MediaValidationError as exc:
                src_path.unlink(missing_ok=True)
                raise HTTPException(status_code=400, detail=str(exc)) from exc

        os.replace(src_path, final_path)
        self.record_owner_upload(owner_id, stored_name, actual_size, storage="disk")
        payload = {
            "ok": True,
            "url": f"/api/teacher-agent/files/{stored_name}",
            "filename": stored_name,
            "originalName": orig_name,
            "ext": ext,
            "sizeBytes": int(size_bytes or actual_size),
            "maxBytes": MAX_UPLOAD_BYTES,
            "isImage": is_image,
            "engine": RUSTUS_ENGINE_NAME,
            "storage": "disk",
        }
        _write_json_atomic(rec_path, {"ownerId": str(owner_id), "result": payload})
        return payload

    def get_tus_result(self, *, tus_id: str, owner_id: str) -> dict[str, Any]:
        rec_path = self._tus_record_path(tus_id)
        if not rec_path.is_file():
            raise HTTPException(status_code=404, detail="TUS-загрузка ещё не финализирована.")
        try:
            data = json.loads(rec_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise HTTPException(status_code=404, detail="Запись TUS повреждена.") from exc
        if str(data.get("ownerId") or "") != str(owner_id):
            raise HTTPException(status_code=404, detail="TUS-загрузка не найдена.")
        res = data.get("result")
        if not isinstance(res, dict):
            raise HTTPException(status_code=404, detail="TUS-загрузка не найдена.")
        return res

    def terminate_tus_record(self, *, tus_id: str) -> dict[str, Any]:
        rec_path = self._tus_record_path(tus_id)
        rec_path.unlink(missing_ok=True)
        return {"ok": True, "terminated": True, "tusId": tus_id}

    @staticmethod
    def _unlink_safe_in_root(root: Path, filename: str) -> bool:
        clean = str(filename or "").strip()
        if not clean or clean in {".", ".."} or Path(clean).name != clean:
            return False
        try:
            root_res = root.resolve()
            candidate = root_res / clean
            if candidate.is_symlink():
                return False
            cand_res = candidate.resolve()
            if not cand_res.is_relative_to(root_res) or cand_res.parent != root_res:
                return False
            if not cand_res.is_file():
                return False
            cand_res.unlink(missing_ok=True)
            return True
        except OSError:
            return False

    def clear_owner_uploads(self, owner_id: str) -> dict[str, int]:
        """Удаляет локальные загруженные файлы, медиа, PDF-превью, чанки и TUS-записи владельца."""
        target_owner = str(owner_id or "").strip()
        if not target_owner:
            return {"filesRemoved": 0, "stagingRemoved": 0, "tusRemoved": 0}

        files_removed = 0
        staging_removed = 0
        tus_removed = 0

        files_root = self.files_dir.resolve()
        media_root = (self.files_dir.parent / "course_media").resolve()
        preview_dir = self.files_dir / "_pdf_preview_220"

        def _remove_file_and_previews(fname: str) -> int:
            removed = 0
            if self._unlink_safe_in_root(files_root, fname):
                removed += 1
                if preview_dir.is_dir():
                    stem = Path(fname).stem
                    if stem:
                        for preview_file in preview_dir.glob(f"{stem}-*.png"):
                            self._unlink_safe_in_root(preview_dir, preview_file.name)
            if self._unlink_safe_in_root(media_root, fname):
                removed += 1
            return removed

        q_path = self._owner_quota_path(target_owner)
        if q_path.is_file():
            try:
                data = json.loads(q_path.read_text(encoding="utf-8"))
                files_map = data.get("files") if isinstance(data, dict) else {}
                if isinstance(files_map, dict):
                    for fname, entry in files_map.items():
                        storage_kind = (
                            str(entry.get("storage") or "disk").lower()
                            if isinstance(entry, dict)
                            else "disk"
                        )
                        if storage_kind != "s3":
                            files_removed += _remove_file_and_previews(str(fname))
            except Exception:
                pass
            try:
                q_path.unlink(missing_ok=True)
            except OSError:
                pass

        if self.staging_root.is_dir():
            for entry in self.staging_root.iterdir():
                if not entry.is_dir() or not entry.name.startswith("up-"):
                    continue
                meta_path = entry / "meta.json"
                if not meta_path.is_file():
                    continue
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    if str(meta.get("ownerId") or "") == target_owner:
                        self._cleanup_session(entry, meta)
                        staging_removed += 1
                except Exception:
                    continue

        if self.tus_registry_dir.is_dir():
            for rec_file in self.tus_registry_dir.glob("*.json"):
                try:
                    data = json.loads(rec_file.read_text(encoding="utf-8"))
                except Exception:
                    continue
                if str(data.get("ownerId") or "") != target_owner:
                    continue
                res = data.get("result")
                if isinstance(res, dict):
                    storage_kind = str(res.get("storage") or "disk").lower()
                    fname = str(res.get("filename") or "").strip()
                    if storage_kind != "s3" and fname:
                        files_removed += _remove_file_and_previews(fname)
                try:
                    rec_file.unlink(missing_ok=True)
                    tus_removed += 1
                except OSError:
                    pass

        return {
            "filesRemoved": files_removed,
            "stagingRemoved": staging_removed,
            "tusRemoved": tus_removed,
        }
