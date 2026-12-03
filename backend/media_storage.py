"""Унифицированное объектное хранилище медиа на Apache OpenDAL (Rust): локальный том или S3/Yandex/MinIO/R2."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
from pathlib import Path
import threading
from typing import Any
from urllib.parse import quote

from opendal import AsyncOperator, exceptions as opendal_exceptions

from .config import MediaConfig, Settings

STORAGE_ENGINE_NAME = "opendal-rust"

_OPENDAL_ERRORS = tuple(
    v for v in vars(opendal_exceptions).values() if isinstance(v, type) and issubclass(v, Exception)
)


class MediaValidationError(Exception):
    """Ошибка проверки формата, подписи или размера загружаемого файла."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


class MediaStorageError(Exception):
    """Ошибка записи, чтения или удаления объекта в хранилище."""

    def __init__(self, code: str, message: str, status: int = 502) -> None:
        self.code = code
        self.message = message
        self.status = status
        super().__init__(message)


def detect_and_validate_media(
    data: bytes,
    *,
    allow_pdf: bool = False,
    max_bytes: int = 5 * 1024 * 1024,
) -> tuple[str, str]:
    """Определяет реальный MIME и расширение файла по магическим байтам (отсекает SVG/HTML/скрипты)."""
    if not data:
        raise MediaValidationError("empty_file", "Выбран пустой файл.", 400)
    if len(data) > max_bytes:
        limit_mb = round(max_bytes / (1024 * 1024), 1)
        raise MediaValidationError(
            "file_too_large",
            f"Файл превышает допустимый размер ({limit_mb:g} МБ).",
            413,
        )

    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif"
    if allow_pdf and data.startswith(b"%PDF-"):
        return "application/pdf", "pdf"

    allowed_hint = "JPG, PNG, WebP, GIF или PDF" if allow_pdf else "JPG, PNG, WebP или GIF"
    raise MediaValidationError(
        "unsupported_media_type",
        f"Неподдерживаемый формат файла. Допустимы только {allowed_hint}.",
        400,
    )


_FORBIDDEN_CHAT_EXTS = frozenset({
    ".html", ".htm", ".svg", ".js", ".mjs", ".exe", ".bat", ".cmd",
    ".sh", ".ps1", ".msi", ".dll", ".php", ".jsp", ".py",
})
_CHAT_OOXML_TYPES = {
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"),
    ".odt": ("application/vnd.oasis.opendocument.text", "odt"),
    ".zip": ("application/zip", "zip"),
}
_CHAT_OLE2_TYPES = {
    ".doc": ("application/msword", "doc"),
    ".xls": ("application/vnd.ms-excel", "xls"),
    ".ppt": ("application/vnd.ms-powerpoint", "ppt"),
}
_CHAT_UNSUPPORTED_MSG = (
    "Неподдерживаемый формат файла. Допустимы фото (JPG, PNG, WebP, GIF) и файлы "
    "(PDF, DOC/DOCX, XLS/XLSX, PPT/PPTX, TXT, CSV, MD, RTF, ZIP)."
)


def detect_and_validate_chat_file(
    data: bytes,
    filename: str = "",
    *,
    max_bytes: int = 20 * 1024 * 1024,
) -> tuple[str, str, bool]:
    """Определяет MIME, расширение и признак изображения для вложений чата с защитой от активного контента."""
    if not data:
        raise MediaValidationError("empty_file", "Выбран пустой файл.", 400)
    if len(data) > max_bytes:
        limit_mb = round(max_bytes / (1024 * 1024), 1)
        raise MediaValidationError(
            "file_too_large",
            f"Файл превышает допустимый размер ({limit_mb:g} МБ).",
            413,
        )

    ext_hint = Path(str(filename or "")).suffix.lower()
    if ext_hint in _FORBIDDEN_CHAT_EXTS:
        raise MediaValidationError("unsupported_media_type", _CHAT_UNSUPPORTED_MSG, 400)

    if data.startswith((b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"#!")):
        raise MediaValidationError("unsupported_media_type", _CHAT_UNSUPPORTED_MSG, 400)
    head_txt = data[:512].lstrip().lower()
    if head_txt.startswith((b"<svg", b"<!doctype", b"<html", b"<script", b"<?php", b"<?xml")):
        raise MediaValidationError("unsupported_media_type", _CHAT_UNSUPPORTED_MSG, 400)

    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", "jpg", True
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", "png", True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", "webp", True
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif", "gif", True

    if data.startswith(b"%PDF-"):
        return "application/pdf", "pdf", False
    if data.startswith((b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")):
        mime, ext = _CHAT_OOXML_TYPES.get(ext_hint, ("application/zip", "zip"))
        return mime, ext, False
    if data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        mime, ext = _CHAT_OLE2_TYPES.get(ext_hint, ("application/msword", "doc"))
        return mime, ext, False
    if data.startswith(b"{\\rtf"):
        return "application/rtf", "rtf", False

    if ext_hint in (".txt", ".csv", ".md") and b"\x00" not in data:
        decoded_ok = False
        for enc in ("utf-8", "cp1251"):
            try:
                data.decode(enc)
                decoded_ok = True
                break
            except UnicodeDecodeError:
                continue
        if decoded_ok:
            return "text/plain; charset=utf-8", ext_hint.lstrip("."), False

    raise MediaValidationError("unsupported_media_type", _CHAT_UNSUPPORTED_MSG, 400)


def webp_supported() -> bool:
    """Проверяет доступность кодировщика WebP в установленной библиотеке Pillow."""
    try:
        from PIL import features

        return bool(features.check("webp"))
    except Exception:
        return False


def normalize_avatar_image(
    data: bytes,
    mime: str,
    ext: str,
    *,
    max_dim: int = 512,
    quality: int = 82,
    enabled: bool = True,
) -> tuple[bytes, str, str, dict[str, Any]]:
    """Поворачивает по EXIF, уменьшает до max_dim, очищает метаданные и сжимает в WebP."""
    raw_len = len(data)
    if not enabled:
        return (
            data,
            mime,
            ext,
            {
                "normalized": False,
                "reason": "disabled",
                "originalBytes": raw_len,
                "outputBytes": raw_len,
                "exifStripped": False,
            },
        )
    try:
        from PIL import Image, ImageOps, UnidentifiedImageError, features
    except ImportError:
        return (
            data,
            mime,
            ext,
            {
                "normalized": False,
                "reason": "pillow_unavailable",
                "originalBytes": raw_len,
                "outputBytes": raw_len,
                "exifStripped": False,
            },
        )
    if not features.check("webp"):
        return (
            data,
            mime,
            ext,
            {
                "normalized": False,
                "reason": "webp_codec_unavailable",
                "originalBytes": raw_len,
                "outputBytes": raw_len,
                "exifStripped": False,
            },
        )

    eff_dim = max(64, min(2048, int(max_dim or 512)))
    eff_quality = max(40, min(98, int(quality or 82)))
    prev_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = 25_000_000
    try:
        with Image.open(io.BytesIO(data)) as opened:
            if getattr(opened, "is_animated", False):
                opened.seek(0)
            transposed = ImageOps.exif_transpose(opened)
            orig_w, orig_h = transposed.size
            if orig_w <= 0 or orig_h <= 0:
                raise MediaValidationError("invalid_image", "Изображение не содержит пикселей.", 400)
            has_alpha = transposed.mode in ("RGBA", "LA") or (
                transposed.mode == "P" and "transparency" in transposed.info
            )
            converted = transposed.convert("RGBA" if has_alpha else "RGB")
            if max(orig_w, orig_h) > eff_dim:
                resampling = getattr(Image, "Resampling", Image).LANCZOS
                converted.thumbnail((eff_dim, eff_dim), resampling)
            clean = Image.frombytes(converted.mode, converted.size, converted.tobytes())
            out = io.BytesIO()
            clean.save(out, format="WEBP", quality=eff_quality, method=4)
            webp_bytes = out.getvalue()
            return (
                webp_bytes,
                "image/webp",
                "webp",
                {
                    "normalized": True,
                    "originalWidth": int(orig_w),
                    "originalHeight": int(orig_h),
                    "width": int(clean.width),
                    "height": int(clean.height),
                    "originalBytes": raw_len,
                    "outputBytes": len(webp_bytes),
                    "exifStripped": True,
                },
            )
    except MediaValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise MediaValidationError("image_too_large", "Слишком большое разрешение изображения.", 400) from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise MediaValidationError("invalid_image", "Файл изображения повреждён или не поддерживается.", 400) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max_pixels


def _run_sync(coro_factory: Any) -> Any:
    """Выполняет фабрику корутины внутри asyncio.run() (PyO3/OpenDAL требует активный loop в момент вызова)."""
    async def _runner() -> Any:
        return await coro_factory()

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_runner())
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, _runner()).result()


def _normalize_bucket_key(bucket: str, key: str) -> tuple[str, str]:
    raw_bucket = str(bucket or "").strip().strip("/")
    raw_key = str(key or "").strip().strip("/")
    if not raw_bucket or not raw_key or "\\" in raw_bucket or "\\" in raw_key or "\x00" in raw_bucket or "\x00" in raw_key:
        raise MediaStorageError("invalid_key", "Некорректный путь объекта.", 400)
    b_parts = [p for p in raw_bucket.split("/") if p]
    k_parts = [p for p in raw_key.split("/") if p]
    if len(b_parts) != 1 or b_parts[0] in (".", "..") or any(p in (".", "..") for p in k_parts):
        raise MediaStorageError("invalid_key", "Выход за границы бакета запрещён.", 400)
    return b_parts[0], "/".join(k_parts)


def _s3_opendal_options(
    *,
    bucket: str,
    endpoint_url: str,
    region: str,
    access_key: str,
    secret_key: str,
) -> dict[str, str]:
    clean_bucket = str(bucket or "").strip().strip("/")
    clean_endpoint = str(endpoint_url or "").strip().rstrip("/")
    clean_region = str(region or "ru-central1").strip() or "ru-central1"
    if not clean_bucket or not clean_endpoint or not access_key or not secret_key:
        raise MediaStorageError("s3_not_configured", "Параметры S3 не заполнены.", 500)
    return {
        "bucket": clean_bucket,
        "endpoint": clean_endpoint,
        "region": clean_region,
        "access_key_id": str(access_key),
        "secret_access_key": str(secret_key),
        "disable_config_load": "true",
        "disable_ec2_metadata": "true",
    }


def create_opendal_s3_operator(
    *,
    bucket: str,
    endpoint_url: str,
    region: str,
    access_key: str,
    secret_key: str,
    async_mode: bool = False,
) -> Any:
    """Создаёт оператор Apache OpenDAL (Rust) для S3-совместимых облаков (Yandex/Selectel/Timeweb/MinIO/R2)."""
    from opendal import Operator

    opts = _s3_opendal_options(
        bucket=bucket,
        endpoint_url=endpoint_url,
        region=region,
        access_key=access_key,
        secret_key=secret_key,
    )
    if async_mode:
        return AsyncOperator("s3", **opts)
    return Operator("s3", **opts)


def build_s3_presigned_url(
    *,
    endpoint_url: str,
    region: str,
    access_key: str,
    secret_key: str,
    bucket: str,
    key: str,
    expires_sec: int = 900,
) -> str:
    """Генерирует временную presigned GET-ссылку средствами Rust reqsign внутри Apache OpenDAL."""
    clean_bucket, clean_key = _normalize_bucket_key(bucket, key)
    ttl = max(60, min(604800, int(expires_sec)))
    op = create_opendal_s3_operator(
        bucket=clean_bucket,
        endpoint_url=endpoint_url,
        region=region,
        access_key=access_key,
        secret_key=secret_key,
        async_mode=True,
    )
    req = _run_sync(lambda: op.presign_read(clean_key, ttl))
    return str(req.url)


class OpenDALObjectStorage:
    """Единое асинхронное хранилище объектов (локальный диск / S3 / MinIO / Yandex / R2) на Apache OpenDAL (Rust)."""

    engine = STORAGE_ENGINE_NAME

    def __init__(
        self,
        *,
        driver: str,
        cfg: MediaConfig,
        base_dir: Path | None = None,
    ) -> None:
        clean_driver = "s3" if str(driver).strip().lower() == "s3" else "local"
        self.driver = clean_driver
        self.cfg = cfg
        self._lock = threading.Lock()
        self._s3_ops: dict[str, AsyncOperator] = {}
        self._fs_op: AsyncOperator | None = None

        if clean_driver == "s3":
            if not cfg.s3_configured or not cfg.s3_endpoint_url or not cfg.s3_access_key_id or not cfg.s3_secret_access_key:
                raise MediaStorageError("s3_not_configured", "Параметры S3 не заполнены.", 500)
            self.endpoint_url = cfg.s3_endpoint_url
            self.region = cfg.s3_region
            self.access_key = cfg.s3_access_key_id
            self.secret_key = cfg.s3_secret_access_key
            self.base_dir = Path(base_dir).resolve() if base_dir is not None else None
        else:
            if base_dir is None:
                raise MediaStorageError("storage_config_error", "Не задан локальный каталог хранилища.", 500)
            self.base_dir = Path(base_dir).resolve()
            self.base_dir.mkdir(parents=True, exist_ok=True)
            self._fs_op = AsyncOperator("fs", root=str(self.base_dir))
            self.endpoint_url = None
            self.region = None
            self.access_key = None
            self.secret_key = None

    def _resolve_op_and_path(self, bucket: str, key: str) -> tuple[AsyncOperator, str]:
        clean_bucket, clean_key = _normalize_bucket_key(bucket, key)
        if self.driver == "local":
            assert self.base_dir is not None and self._fs_op is not None
            target = (self.base_dir / clean_bucket / clean_key).resolve()
            root_bucket = (self.base_dir / clean_bucket).resolve()
            if not target.is_relative_to(root_bucket):
                raise MediaStorageError("invalid_key", "Выход за границы бакета запрещён.", 400)
            return self._fs_op, f"{clean_bucket}/{clean_key}"

        with self._lock:
            op = self._s3_ops.get(clean_bucket)
            if op is None:
                op = create_opendal_s3_operator(
                    bucket=clean_bucket,
                    endpoint_url=str(self.endpoint_url or ""),
                    region=str(self.region or "ru-central1"),
                    access_key=str(self.access_key or ""),
                    secret_key=str(self.secret_key or ""),
                    async_mode=True,
                )
                self._s3_ops[clean_bucket] = op
        return op, clean_key

    async def put_object(self, bucket: str, key: str, data: bytes, content_type: str = "") -> dict[str, Any]:
        op, obj_path = self._resolve_op_and_path(bucket, key)
        kwargs: dict[str, Any] = {}
        if self.driver == "s3" and content_type:
            kwargs["content_type"] = content_type
        try:
            await op.write(obj_path, data, **kwargs)
        except _OPENDAL_ERRORS as exc:
            raise MediaStorageError("storage_write_failed", f"Ошибка записи в хранилище: {exc}", 502) from exc
        return {
            "driver": self.driver,
            "engine": self.engine,
            "bucket": bucket,
            "objectKey": key,
            "sizeBytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    async def put_stream(self, bucket: str, key: str, chunks: Any, content_type: str = "") -> dict[str, Any]:
        """Потоковая/multipart загрузка в OpenDAL без буферизации всего объекта в памяти."""
        op, obj_path = self._resolve_op_and_path(bucket, key)
        kwargs: dict[str, Any] = {}
        if self.driver == "s3" and content_type:
            kwargs["content_type"] = content_type
        hasher = hashlib.sha256()
        total = 0
        try:
            async with await op.open(obj_path, "wb", **kwargs) as writer:
                if hasattr(chunks, "__aiter__"):
                    async for part in chunks:
                        if part:
                            bpart = bytes(part)
                            await writer.write(bpart)
                            hasher.update(bpart)
                            total += len(bpart)
                else:
                    for part in chunks:
                        if part:
                            bpart = bytes(part)
                            await writer.write(bpart)
                            hasher.update(bpart)
                            total += len(bpart)
        except _OPENDAL_ERRORS as exc:
            raise MediaStorageError("storage_write_failed", f"Ошибка потоковой записи в хранилище: {exc}", 502) from exc
        return {
            "driver": self.driver,
            "engine": self.engine,
            "bucket": bucket,
            "objectKey": key,
            "sizeBytes": total,
            "sha256": hasher.hexdigest(),
        }

    async def get_object(self, bucket: str, key: str) -> bytes:
        op, obj_path = self._resolve_op_and_path(bucket, key)
        try:
            return bytes(await op.read(obj_path))
        except opendal_exceptions.NotFound as exc:
            raise MediaStorageError("media_not_found", "Файл не найден в хранилище.", 404) from exc
        except _OPENDAL_ERRORS as exc:
            raise MediaStorageError("storage_read_failed", f"Ошибка чтения из хранилища: {exc}", 502) from exc

    async def iter_object(self, bucket: str, key: str, *, chunk_size: int = 262_144) -> AsyncIterator[bytes]:
        """Потоковое чтение объекта из OpenDAL чанками."""
        op, obj_path = self._resolve_op_and_path(bucket, key)
        step = max(4096, int(chunk_size or 262_144))
        try:
            async with await op.open(obj_path, "rb") as reader:
                while True:
                    chunk = await reader.read(step)
                    if not chunk:
                        break
                    yield bytes(chunk)
        except opendal_exceptions.NotFound as exc:
            raise MediaStorageError("media_not_found", "Файл не найден в хранилище.", 404) from exc
        except _OPENDAL_ERRORS as exc:
            raise MediaStorageError("storage_read_failed", f"Ошибка потокового чтения из хранилища: {exc}", 502) from exc

    async def delete_object(self, bucket: str, key: str) -> None:
        op, obj_path = self._resolve_op_and_path(bucket, key)
        try:
            await op.delete(obj_path)
        except opendal_exceptions.NotFound:
            return
        except _OPENDAL_ERRORS as exc:
            raise MediaStorageError("storage_delete_failed", f"Ошибка удаления объекта: {exc}", 502) from exc

    def public_url_for(self, asset_id: str, bucket: str, key: str) -> str:
        if self.driver == "s3" and self.cfg.s3_public_base_url:
            clean_key = "/".join(quote(seg, safe="-_.~") for seg in key.strip("/").split("/") if seg)
            return f"{self.cfg.s3_public_base_url}/{quote(bucket.strip('/'), safe='')}/{clean_key}"
        return f"/api/media/public/{asset_id}"

    async def presign_get_url_async(self, bucket: str, key: str) -> str | None:
        if self.driver != "s3":
            return None
        op, obj_path = self._resolve_op_and_path(bucket, key)
        ttl = max(60, min(604800, int(self.cfg.presign_ttl_sec)))
        req = await op.presign_read(obj_path, ttl)
        return str(req.url)

    def presign_get_url(self, bucket: str, key: str) -> str | None:
        if self.driver != "s3":
            return None
        return _run_sync(lambda: self.presign_get_url_async(bucket, key))

    def status(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "driver": self.driver,
            "engine": self.engine,
            "s3Configured": bool(self.cfg.s3_configured),
            "buckets": {
                "avatars": self.cfg.s3_bucket_avatars,
                "diplomas": self.cfg.s3_bucket_diplomas,
                "artifacts": self.cfg.s3_bucket_artifacts,
            },
            "publicBaseUrl": self.cfg.s3_public_base_url,
            "avatarWebp": {
                "enabled": bool(self.cfg.avatar_webp_enabled),
                "pillowWebp": webp_supported(),
                "maxDim": int(self.cfg.avatar_max_dim),
                "quality": int(self.cfg.avatar_webp_quality),
            },
            "redirect": {
                "publicRedirect": bool(self.cfg.public_redirect),
                "privatePresignRedirect": bool(self.cfg.private_presign_redirect),
            },
        }
        if self.driver == "local" and self.base_dir is not None:
            files = 0
            total_bytes = 0
            if self.base_dir.is_dir():
                for p in self.base_dir.rglob("*"):
                    if p.is_file() and not p.name.startswith(".tmp_"):
                        files += 1
                        total_bytes += int(p.stat().st_size)
            out["localDir"] = str(self.base_dir)
            out["filesCount"] = files
            out["totalBytes"] = total_bytes
        else:
            out["endpointUrl"] = self.endpoint_url
            out["region"] = self.region
        return out


class LocalObjectStorage(OpenDALObjectStorage):
    """Совместимый алиас локального OpenDAL-хранилища."""

    def __init__(self, base_dir: Path, cfg: MediaConfig) -> None:
        super().__init__(driver="local", cfg=cfg, base_dir=base_dir)


class S3ObjectStorage(OpenDALObjectStorage):
    """Совместимый алиас S3 OpenDAL-хранилища."""

    def __init__(self, cfg: MediaConfig, *, http_getter: Any = None) -> None:
        del http_getter
        super().__init__(driver="s3", cfg=cfg)


def create_media_storage(
    settings: Settings,
    *,
    http_getter: Any = None,
) -> OpenDALObjectStorage:
    """Создаёт единый OpenDALObjectStorage (S3 при настроенном S3 или локальный диск)."""
    del http_getter
    cfg = settings.media
    mode = (cfg.storage or "auto").strip().lower()
    use_s3 = (mode == "s3" and cfg.s3_configured) or (mode == "auto" and cfg.s3_configured)
    if use_s3:
        return OpenDALObjectStorage(driver="s3", cfg=cfg)
    local_root = cfg.local_dir or (Path(settings.data_dir).resolve() / "media")
    return OpenDALObjectStorage(driver="local", cfg=cfg, base_dir=local_root)


__all__ = [
    "LocalObjectStorage",
    "MediaStorageError",
    "MediaValidationError",
    "OpenDALObjectStorage",
    "S3ObjectStorage",
    "STORAGE_ENGINE_NAME",
    "build_s3_presigned_url",
    "create_media_storage",
    "create_opendal_s3_operator",
    "detect_and_validate_chat_file",
    "detect_and_validate_media",
    "normalize_avatar_image",
    "webp_supported",
]
