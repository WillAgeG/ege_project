"""Резервное копирование БД: дедуплицированные шифрованные снапшоты Rustic (Rust) или OpenDAL/AES-256."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from typing import Any, Iterator

from . import fast_json as json
from .config import BackupConfig, Settings
from .media_storage import STORAGE_ENGINE_NAME, create_opendal_s3_operator
from .teacher_agent.config import resolve_teacher_agent_db_path

RUSTIC_ENGINE_NAME = "rustic-rust"
LEGACY_ENGINE_NAME = "legacy-gzip"
_SNAPSHOT_ID_RE = re.compile(r"^(?:latest|[a-f0-9]{6,64})$")


def resolve_rustic_binary(explicit: str | None = None) -> str | None:
    """Находит исполняемый файл rustic в PATH или стандартных каталогах."""
    candidates = [
        str(explicit or "").strip(),
        shutil.which("rustic") or "",
        "/opt/homebrew/bin/rustic",
        "/usr/local/bin/rustic",
        "/usr/bin/rustic",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _toml_str(value: str) -> str:
    escaped = str(value or "").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _parse_iso_ts(raw: Any) -> float | None:
    s = str(raw or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def encrypt_file_aes256(src: Path, dst: Path, passphrase: str) -> None:
    """Шифрует файл через OpenSSL AES-256-CBC (совместимый legacy-формат)."""
    key = str(passphrase or "").strip()
    if not key:
        raise ValueError("Пустой ключ шифрования BACKUP_ENCRYPTION_KEY")
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        raise RuntimeError("openssl недоступен для шифрования бэкапа")
    env = dict(os.environ)
    env["_VEKTOR_BACKUP_KEY"] = key
    proc = subprocess.run(
        [
            openssl_bin,
            "enc",
            "-aes-256-cbc",
            "-pbkdf2",
            "-iter",
            "100000",
            "-salt",
            "-in",
            str(src),
            "-out",
            str(dst),
            "-pass",
            "env:_VEKTOR_BACKUP_KEY",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0 or not dst.is_file() or dst.stat().st_size == 0:
        raise RuntimeError((proc.stderr or proc.stdout or "openssl encrypt failed").strip())


def decrypt_file_aes256(src: Path, dst: Path, passphrase: str) -> None:
    """Расшифровывает .enc бэкап, созданный encrypt_file_aes256."""
    key = str(passphrase or "").strip()
    if not key:
        raise ValueError("Пустой ключ шифрования BACKUP_ENCRYPTION_KEY")
    openssl_bin = shutil.which("openssl")
    if not openssl_bin:
        raise RuntimeError("openssl недоступен для расшифровки бэкапа")
    env = dict(os.environ)
    env["_VEKTOR_BACKUP_KEY"] = key
    proc = subprocess.run(
        [
            openssl_bin,
            "enc",
            "-d",
            "-aes-256-cbc",
            "-pbkdf2",
            "-iter",
            "100000",
            "-in",
            str(src),
            "-out",
            str(dst),
            "-pass",
            "env:_VEKTOR_BACKUP_KEY",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0 or not dst.is_file():
        raise RuntimeError((proc.stderr or proc.stdout or "openssl decrypt failed").strip())


class BackupManager:
    """Создаёт инкрементальные дедуплицированные снапшоты Rustic или legacy gzip/OpenDAL S3."""

    def __init__(self, settings: Settings, *, s3_operator: Any | None = None) -> None:
        self.settings = settings
        self.config: BackupConfig = settings.backup
        self._s3_operator = s3_operator
        self._lock = threading.Lock()
        self._last_backup_at: str | None = None
        self._last_backup_epoch: float | None = None
        self._last_file: str | None = None
        self._last_error: str | None = None
        self._last_snapshot_id: str | None = None
        self._snapshots_count: int | None = None
        self._rustic_version: str | None = None
        self._s3_uploads_total = 0
        self._last_s3_upload_at: str | None = None
        self._last_s3_key: str | None = None

    @property
    def backup_dir(self) -> Path:
        if self.config.backup_dir is not None:
            return Path(self.config.backup_dir)
        return Path(self.settings.db_path).resolve().parent / "backups"

    def _rustic_binary(self) -> str | None:
        return resolve_rustic_binary(getattr(self.config, "rustic_bin", None))

    def _use_rustic(self) -> bool:
        mode = str(getattr(self.config, "engine", "auto") or "auto").strip().lower()
        if mode == "legacy":
            return False
        if mode == "rustic":
            return True
        return bool(
            self._rustic_binary()
            and (self.config.encryption_enabled or bool(getattr(self.config, "rustic_repo", None)))
        )

    def _rustic_repo_display(self) -> str:
        explicit = str(getattr(self.config, "rustic_repo", None) or "").strip()
        if explicit:
            return explicit.split("@", 1)[-1] if "@" in explicit and "://" in explicit else explicit
        if self.config.s3_configured:
            prefix = str(self.config.s3_prefix or "backups").strip("/")
            return f"opendal:s3://{self.config.s3_bucket}/{prefix}"
        return str((self.backup_dir / "rustic-repo").resolve())

    def _sqlite_active(self) -> bool:
        mode = (self.settings.db_mode or "auto").strip().lower()
        return mode in ("sqlite", "dual", "auto") and Path(self.settings.db_path).is_file()

    def _teacher_agent_db_path(self) -> Path | None:
        ta_path = resolve_teacher_agent_db_path(self.settings)
        return Path(ta_path) if ta_path else None

    def _teacher_agent_sqlite_active(self) -> bool:
        mode = (self.settings.db_mode or "auto").strip().lower()
        if mode not in ("sqlite", "dual", "auto"):
            return False
        ta_path = self._teacher_agent_db_path()
        if ta_path is None or not ta_path.is_file():
            return False
        return ta_path.resolve() != Path(self.settings.db_path).resolve()

    def _pg_active(self) -> bool:
        mode = (self.settings.db_mode or "auto").strip().lower()
        return bool(
            self.settings.database_url
            and mode in ("postgres", "dual", "auto")
            and shutil.which("pg_dump")
        )

    def _list_archives(self) -> list[Path]:
        bdir = self.backup_dir
        if not bdir.is_dir():
            return []
        files = [
            p
            for p in bdir.iterdir()
            if p.is_file()
            and p.name.startswith("vektor_")
            and p.name.endswith((".db.gz", ".db.gz.enc", ".dump", ".dump.enc"))
        ]
        files.sort(key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
        return files

    @contextmanager
    def _open_rustic_profile(self) -> Iterator[tuple[str, Path, dict[str, str], str, bool]]:
        rustic_bin = self._rustic_binary()
        if not rustic_bin:
            raise RuntimeError("rustic_binary_not_found: установите rustic для дедуплицированных бэкапов")
        pw = str(self.config.encryption_key or "").strip()
        if not pw:
            raise RuntimeError("backup_encryption_key_required: задайте BACKUP_ENCRYPTION_KEY для шифрованного репозитория rustic")

        self.backup_dir.mkdir(parents=True, exist_ok=True)
        cache_dir = (self.backup_dir / ".rustic-cache").resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)

        explicit_repo = str(getattr(self.config, "rustic_repo", None) or "").strip()
        is_s3 = False
        lines = ["[repository]"]
        if explicit_repo:
            lines.append(f"repository = {_toml_str(explicit_repo)}")
            lines.append(f"cache-dir = {_toml_str(str(cache_dir))}")
            is_s3 = explicit_repo.startswith(("opendal:s3", "s3:"))
        elif self.config.s3_configured:
            is_s3 = True
            prefix = str(self.config.s3_prefix or "backups").strip("/")
            root_opt = f"/{prefix}" if prefix else "/"
            lines.extend(
                [
                    'repository = "opendal:s3"',
                    f"cache-dir = {_toml_str(str(cache_dir))}",
                    "",
                    "[repository.options]",
                    f"bucket = {_toml_str(str(self.config.s3_bucket or '').strip('/'))}",
                    f"endpoint = {_toml_str(str(self.config.s3_endpoint_url or '').strip().rstrip('/'))}",
                    f"region = {_toml_str(str(self.config.s3_region or 'ru-central1'))}",
                    f"access_key_id = {_toml_str(str(self.config.s3_access_key_id or ''))}",
                    f"secret_access_key = {_toml_str(str(self.config.s3_secret_access_key or ''))}",
                    f"root = {_toml_str(root_opt)}",
                    'disable_config_load = "true"',
                    'disable_ec2_metadata = "true"',
                ]
            )
        else:
            local_repo = (self.backup_dir / "rustic-repo").resolve()
            local_repo.mkdir(parents=True, exist_ok=True)
            lines.append(f"repository = {_toml_str(str(local_repo))}")
            lines.append(f"cache-dir = {_toml_str(str(cache_dir))}")

        env = dict(os.environ)
        env["RUSTIC_PASSWORD"] = pw

        with tempfile.TemporaryDirectory(prefix="vektor-rustic-prof-") as prof_tmp:
            prof_path = Path(prof_tmp) / "rustic.toml"
            prof_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.chmod(prof_path, 0o600)
            yield rustic_bin, prof_path, env, self._rustic_repo_display(), is_s3

    def _run_rustic_cmd(
        self,
        rustic_bin: str,
        prof_path: Path,
        args: list[str],
        *,
        env: dict[str, str],
        cwd: Path | None = None,
        timeout: int = 300,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [rustic_bin, "-P", str(prof_path), *args],
            env=env,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def _ensure_rustic_repo_initialized(
        self,
        rustic_bin: str,
        prof_path: Path,
        env: dict[str, str],
        *,
        is_s3: bool,
    ) -> None:
        if not is_s3 and not getattr(self.config, "rustic_repo", None):
            if (self.backup_dir / "rustic-repo" / "config").is_file():
                return
        else:
            chk = self._run_rustic_cmd(rustic_bin, prof_path, ["cat", "config"], env=env, timeout=45)
            if chk.returncode == 0:
                return

        init_proc = self._run_rustic_cmd(rustic_bin, prof_path, ["init"], env=env, timeout=90)
        if init_proc.returncode != 0:
            err_msg = (init_proc.stderr or init_proc.stdout or "rustic init failed").strip()
            if "already exists" not in err_msg.lower():
                raise RuntimeError(f"rustic init failed: {err_msg}")

    def _stage_consistent_databases(self, staging_dir: Path) -> list[dict[str, Any]]:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged: list[dict[str, Any]] = []

        if self._sqlite_active():
            dst = staging_dir / "app.db"
            src_conn = sqlite3.connect(str(Path(self.settings.db_path).resolve()), timeout=10.0)
            dst_conn = sqlite3.connect(str(dst))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
            staged.append({"engine": "sqlite", "file": "app.db", "sizeBytes": int(dst.stat().st_size)})

        if self._teacher_agent_sqlite_active():
            ta_path = self._teacher_agent_db_path()
            if ta_path is not None:
                dst_ta = staging_dir / "teacher_agent.db"
                src_conn = sqlite3.connect(str(ta_path.resolve()), timeout=10.0)
                dst_conn = sqlite3.connect(str(dst_ta))
                try:
                    src_conn.backup(dst_conn)
                finally:
                    dst_conn.close()
                    src_conn.close()
                staged.append(
                    {
                        "engine": "teacher_agent_sqlite",
                        "file": "teacher_agent.db",
                        "sizeBytes": int(dst_ta.stat().st_size),
                    }
                )

        if self._pg_active():
            pg_dump = shutil.which("pg_dump")
            if pg_dump and self.settings.database_url:
                dst_pg = staging_dir / "postgres.dump"
                # --compress=0 сохраняет блоки для CDC-дедупликации + сжатия zstd внутри rustic.
                proc = subprocess.run(
                    [
                        pg_dump,
                        self.settings.database_url,
                        "--format=custom",
                        "--compress=0",
                        "--no-owner",
                        "-f",
                        str(dst_pg),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=300,
                    check=False,
                )
                if proc.returncode != 0 or not dst_pg.is_file() or dst_pg.stat().st_size == 0:
                    raise RuntimeError((proc.stderr or proc.stdout or "pg_dump failed").strip())
                staged.append({"engine": "postgres", "file": "postgres.dump", "sizeBytes": int(dst_pg.stat().st_size)})

        return staged

    @staticmethod
    def _extract_snapshots_from_json(raw_stdout: str) -> list[dict[str, Any]]:
        txt = str(raw_stdout or "").strip()
        if not txt:
            return []
        parsed = json.loads(txt)
        items: list[dict[str, Any]] = []
        rows = parsed if isinstance(parsed, list) else [parsed]
        for entry in rows:
            if not isinstance(entry, dict):
                continue
            if isinstance(entry.get("snapshots"), list):
                for snap in entry["snapshots"]:
                    if isinstance(snap, dict):
                        items.append(snap)
            elif entry.get("id"):
                items.append(entry)
        out: list[dict[str, Any]] = []
        for snap in items:
            summary = snap.get("summary") or {}
            out.append(
                {
                    "id": str(snap.get("id") or snap.get("original") or ""),
                    "shortId": str(snap.get("id") or "")[:8],
                    "time": str(snap.get("time") or ""),
                    "tags": list(snap.get("tags") or []),
                    "paths": list(snap.get("paths") or []),
                    "parent": snap.get("parent"),
                    "dataAddedBytes": int(summary.get("data_added") or 0),
                    "dataAddedPackedBytes": int(summary.get("data_added_packed") or 0),
                    "totalBytes": int(summary.get("total_bytes_processed") or 0),
                    "filesNew": int(summary.get("files_new") or 0),
                    "filesChanged": int(summary.get("files_changed") or 0),
                    "filesUnmodified": int(summary.get("files_unmodified") or 0),
                }
            )
        out.sort(key=lambda s: _parse_iso_ts(s.get("time")) or 0.0, reverse=True)
        return out

    def list_snapshots(self) -> list[dict[str, Any]]:
        """Возвращает список дедуплицированных снапшотов Rustic (локальных или S3)."""
        if not self._use_rustic():
            return []
        if (
            not self.config.s3_configured
            and not getattr(self.config, "rustic_repo", None)
            and not (self.backup_dir / "rustic-repo" / "config").is_file()
        ):
            return []
        with self._open_rustic_profile() as (rustic_bin, prof_path, env, _, _):
            proc = self._run_rustic_cmd(rustic_bin, prof_path, ["snapshots", "--json"], env=env, timeout=60)
            if proc.returncode != 0:
                err_txt = (proc.stderr or proc.stdout or "").strip()
                if "no config" in err_txt.lower() or "not found" in err_txt.lower():
                    return []
                raise RuntimeError(f"rustic snapshots failed: {err_txt}")
            snaps = self._extract_snapshots_from_json(proc.stdout)
            self._snapshots_count = len(snaps)
            if snaps and not self._last_snapshot_id:
                self._last_snapshot_id = snaps[0]["id"]
            return snaps

    def restore_snapshot(self, snapshot_id: str, target_dir: Path) -> dict[str, Any]:
        """Восстанавливает выбранный снапшот Rustic (latest или hex-ID) в target_dir."""
        clean_id = str(snapshot_id or "").strip().lower()
        if not _SNAPSHOT_ID_RE.match(clean_id):
            raise ValueError("Некорректный идентификатор снапшота")
        dest = Path(target_dir).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        with self._open_rustic_profile() as (rustic_bin, prof_path, env, _, _):
            proc = self._run_rustic_cmd(
                rustic_bin,
                prof_path,
                ["restore", clean_id, str(dest)],
                env=env,
                timeout=300,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"rustic restore failed: {(proc.stderr or proc.stdout).strip()}")
        restored = sorted(str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file())
        return {
            "ok": True,
            "backupEngine": RUSTIC_ENGINE_NAME,
            "snapshotId": clean_id,
            "targetDir": str(dest),
            "files": restored,
        }

    def should_run_scheduled(self, now_utc: datetime | None = None) -> bool:
        if not self.config.enabled:
            return False
        if not (self._sqlite_active() or self._teacher_agent_sqlite_active() or self._pg_active()):
            return False
        now_ts = (now_utc or datetime.now(timezone.utc)).timestamp()
        last_ts = self._last_backup_epoch
        if last_ts is None:
            archives = self._list_archives()
            if archives:
                last_ts = archives[0].stat().st_mtime
                self._last_backup_epoch = last_ts
                self._last_file = archives[0].name
                self._last_backup_at = datetime.fromtimestamp(last_ts, tz=timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                )
            elif self._use_rustic() and self.config.encryption_enabled:
                try:
                    snaps = self.list_snapshots()
                    if snaps:
                        parsed_ts = _parse_iso_ts(snaps[0].get("time"))
                        if parsed_ts is not None:
                            last_ts = parsed_ts
                            self._last_backup_epoch = parsed_ts
                            self._last_snapshot_id = snaps[0]["id"]
                            self._last_file = f"snapshot:{snaps[0]['shortId']}"
                            self._last_backup_at = datetime.fromtimestamp(parsed_ts, tz=timezone.utc).strftime(
                                "%Y-%m-%dT%H:%M:%SZ"
                            )
                except Exception:
                    last_ts = None
        if last_ts is None:
            return True
        return (now_ts - last_ts) >= float(self.config.interval_hours * 3600)

    def _finalize_artifact(self, *, tmp_plain: Path, final_plain: Path, engine: str) -> dict[str, Any]:
        if self.config.encryption_enabled:
            tmp_enc = tmp_plain.with_name(f"{tmp_plain.name}.enc")
            final_enc = Path(f"{final_plain}.enc")
            sha_path = Path(f"{final_enc}.sha256")
            try:
                encrypt_file_aes256(tmp_plain, tmp_enc, str(self.config.encryption_key or ""))
                digest = _sha256_file(tmp_enc)
                os.replace(tmp_enc, final_enc)
                sha_path.write_text(f"{digest}  {final_enc.name}\n", encoding="utf-8")
                return {
                    "engine": engine,
                    "file": final_enc.name,
                    "path": str(final_enc),
                    "shaPath": str(sha_path),
                    "sizeBytes": int(final_enc.stat().st_size),
                    "sha256": digest,
                    "encrypted": True,
                    "cipher": "aes-256-cbc-pbkdf2",
                }
            finally:
                tmp_enc.unlink(missing_ok=True)

        sha_path = Path(f"{final_plain}.sha256")
        digest = _sha256_file(tmp_plain)
        os.replace(tmp_plain, final_plain)
        sha_path.write_text(f"{digest}  {final_plain.name}\n", encoding="utf-8")
        return {
            "engine": engine,
            "file": final_plain.name,
            "path": str(final_plain),
            "shaPath": str(sha_path),
            "sizeBytes": int(final_plain.stat().st_size),
            "sha256": digest,
            "encrypted": False,
        }

    def _upload_to_s3(self, item: dict[str, Any]) -> dict[str, Any]:
        if self.config.s3_require_encryption and not item.get("encrypted"):
            raise RuntimeError(
                "backup_encryption_key_required: задайте BACKUP_ENCRYPTION_KEY для выгрузки в S3"
            )
        if not self.config.s3_configured:
            return {"s3Uploaded": False}

        bucket = str(self.config.s3_bucket)
        endpoint = str(self.config.s3_endpoint_url)
        region = str(self.config.s3_region or "ru-central1")
        access_key = str(self.config.s3_access_key_id)
        secret_key = str(self.config.s3_secret_access_key)
        prefix = str(self.config.s3_prefix or "backups").strip("/")

        art_path = Path(str(item["path"]))
        sha_path = Path(str(item.get("shaPath") or f"{art_path}.sha256"))
        obj_key = f"{prefix}/{art_path.name}" if prefix else art_path.name
        sha_key = f"{obj_key}.sha256"

        sha_bytes = sha_path.read_bytes() if sha_path.is_file() else f"{item['sha256']}  {art_path.name}\n".encode("utf-8")

        op = self._s3_operator or create_opendal_s3_operator(
            bucket=bucket,
            endpoint_url=endpoint,
            region=region,
            access_key=access_key,
            secret_key=secret_key,
            async_mode=False,
        )
        with op.open(obj_key, "wb") as dst, art_path.open("rb") as src:
            while True:
                chunk = src.read(1024 * 1024)
                if not chunk:
                    break
                dst.write(chunk)
        op.write(sha_key, sha_bytes, content_type="text/plain; charset=utf-8")

        return {
            "s3Uploaded": True,
            "s3Engine": STORAGE_ENGINE_NAME,
            "s3Bucket": bucket,
            "s3Key": obj_key,
            "s3ShaKey": sha_key,
        }

    def _backup_sqlite_file(
        self,
        *,
        src_path: Path,
        ts_label: str,
        filename_prefix: str,
        engine: str,
    ) -> dict[str, Any]:
        resolved_src = Path(src_path).resolve()
        bdir = self.backup_dir
        bdir.mkdir(parents=True, exist_ok=True)
        tmp_raw = bdir / f".tmp_{filename_prefix}_{ts_label}_{os.getpid()}.db"
        tmp_gz = bdir / f".tmp_{filename_prefix}_{ts_label}_{os.getpid()}.db.gz"
        final_gz = bdir / f"{filename_prefix}_{ts_label}.db.gz"

        try:
            src_conn = sqlite3.connect(str(resolved_src), timeout=10.0)
            dst_conn = sqlite3.connect(str(tmp_raw))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            with tmp_raw.open("rb") as f_in, gzip.open(tmp_gz, "wb", compresslevel=6) as f_out:
                shutil.copyfileobj(f_in, f_out, length=65536)

            return self._finalize_artifact(tmp_plain=tmp_gz, final_plain=final_gz, engine=engine)
        finally:
            tmp_raw.unlink(missing_ok=True)
            tmp_gz.unlink(missing_ok=True)

    def _backup_sqlite(self, ts_label: str) -> dict[str, Any]:
        return self._backup_sqlite_file(
            src_path=Path(self.settings.db_path),
            ts_label=ts_label,
            filename_prefix="vektor_sqlite",
            engine="sqlite",
        )

    def _backup_teacher_agent_sqlite(self, ts_label: str) -> dict[str, Any]:
        ta_path = self._teacher_agent_db_path()
        if ta_path is None:
            raise RuntimeError("teacher_agent.db path unavailable")
        return self._backup_sqlite_file(
            src_path=ta_path,
            ts_label=ts_label,
            filename_prefix="vektor_teacher_agent",
            engine="teacher_agent_sqlite",
        )

    def _backup_postgres(self, ts_label: str) -> dict[str, Any]:
        pg_dump = shutil.which("pg_dump")
        if not pg_dump or not self.settings.database_url:
            raise RuntimeError("pg_dump или DATABASE_URL недоступны")
        bdir = self.backup_dir
        bdir.mkdir(parents=True, exist_ok=True)
        tmp_dump = bdir / f".tmp_{ts_label}_{os.getpid()}.dump"
        final_dump = bdir / f"vektor_pg_{ts_label}.dump"
        try:
            proc = subprocess.run(
                [
                    pg_dump,
                    self.settings.database_url,
                    "--format=custom",
                    "--compress=9",
                    "--no-owner",
                    "-f",
                    str(tmp_dump),
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if proc.returncode != 0 or not tmp_dump.is_file() or tmp_dump.stat().st_size == 0:
                raise RuntimeError((proc.stderr or proc.stdout or "pg_dump failed").strip())
            return self._finalize_artifact(tmp_plain=tmp_dump, final_plain=final_dump, engine="postgres")
        finally:
            tmp_dump.unlink(missing_ok=True)

    def _prune_old_backups(self, now_ts: float) -> int:
        bdir = self.backup_dir
        if not bdir.is_dir():
            return 0
        cutoff = now_ts - float(max(1, self.config.retention_days) * 86400)
        removed = 0
        for item in self._list_archives():
            if item.stat().st_mtime < cutoff:
                item.unlink(missing_ok=True)
                Path(f"{item}.sha256").unlink(missing_ok=True)
                removed += 1
        return removed

    def _run_rustic_backup(self, *, ran_iso: str) -> dict[str, Any]:
        staging_dir = (self.backup_dir / ".staging").resolve()
        try:
            with self._open_rustic_profile() as (rustic_bin, prof_path, env, repo_disp, is_s3):
                staged = self._stage_consistent_databases(staging_dir)
                if not staged:
                    return {
                        "ok": True,
                        "ranAt": ran_iso,
                        "backupEngine": RUSTIC_ENGINE_NAME,
                        "rusticRepo": repo_disp,
                        "created": [],
                        "s3UploadedCount": 0,
                        "prunedCount": 0,
                        "errors": [],
                        "error": None,
                    }

                self._ensure_rustic_repo_initialized(rustic_bin, prof_path, env, is_s3=is_s3)

                b_proc = self._run_rustic_cmd(
                    rustic_bin,
                    prof_path,
                    ["backup", "--json", "--tag", "vektor", "."],
                    env=env,
                    cwd=staging_dir,
                    timeout=300,
                )
                if b_proc.returncode != 0:
                    raise RuntimeError(f"rustic backup failed: {(b_proc.stderr or b_proc.stdout).strip()}")

                b_json = json.loads(b_proc.stdout.strip())
                snap_id = str(b_json.get("id") or "")
                summary = b_json.get("summary") or {}
                data_added = int(summary.get("data_added") or 0)
                data_added_packed = int(summary.get("data_added_packed") or 0)
                total_bytes = int(summary.get("total_bytes_processed") or 0)

                keep_days = max(1, int(self.config.retention_days))
                f_proc = self._run_rustic_cmd(
                    rustic_bin,
                    prof_path,
                    ["forget", "--keep-within", f"{keep_days}d", "--keep-last", "1", "--prune"],
                    env=env,
                    timeout=180,
                )
                errors: list[str] = []
                if f_proc.returncode != 0:
                    errors.append(f"rustic forget: {(f_proc.stderr or f_proc.stdout).strip()}")

                snaps_proc = self._run_rustic_cmd(rustic_bin, prof_path, ["snapshots", "--json"], env=env, timeout=60)
                if snaps_proc.returncode == 0:
                    snaps_list = self._extract_snapshots_from_json(snaps_proc.stdout)
                    self._snapshots_count = len(snaps_list)

                created: list[dict[str, Any]] = []
                for item in staged:
                    entry: dict[str, Any] = {
                        "engine": item["engine"],
                        "backupEngine": RUSTIC_ENGINE_NAME,
                        "file": item["file"],
                        "snapshotId": snap_id,
                        "sizeBytes": item["sizeBytes"],
                        "dataAddedBytes": data_added,
                        "dataAddedPackedBytes": data_added_packed,
                        "totalBytes": total_bytes,
                        "encrypted": True,
                        "cipher": "chacha20-poly1305",
                        "deduplicated": True,
                    }
                    if is_s3:
                        entry["s3Uploaded"] = True
                        entry["s3Engine"] = RUSTIC_ENGINE_NAME
                        entry["s3Bucket"] = self.config.s3_bucket
                        entry["s3Key"] = f"{str(self.config.s3_prefix or 'backups').strip('/')}/snapshots/{snap_id[:12]}"
                    created.append(entry)

                self._last_snapshot_id = snap_id
                self._last_backup_at = ran_iso
                self._last_backup_epoch = time.time()
                self._last_file = f"snapshot:{snap_id[:12]}"
                if is_s3:
                    self._s3_uploads_total += 1
                    self._last_s3_upload_at = ran_iso
                    self._last_s3_key = f"{str(self.config.s3_prefix or 'backups').strip('/')}/snapshots/{snap_id[:12]}"

                self._last_error = "; ".join(errors) if errors else None
                return {
                    "ok": not errors,
                    "ranAt": ran_iso,
                    "backupEngine": RUSTIC_ENGINE_NAME,
                    "rusticRepo": repo_disp,
                    "snapshotId": snap_id,
                    "parentSnapshotId": b_json.get("parent"),
                    "dataAddedBytes": data_added,
                    "dataAddedPackedBytes": data_added_packed,
                    "totalBytes": total_bytes,
                    "deduplicated": True,
                    "encrypted": True,
                    "cipher": "chacha20-poly1305",
                    "created": created,
                    "s3UploadedCount": 1 if is_s3 else 0,
                    "prunedCount": 0,
                    "errors": errors,
                    "error": self._last_error,
                }
        except Exception as exc:
            err_msg = str(exc)
            self._last_error = err_msg
            return {
                "ok": False,
                "ranAt": ran_iso,
                "backupEngine": RUSTIC_ENGINE_NAME,
                "created": [],
                "s3UploadedCount": 0,
                "prunedCount": 0,
                "errors": [err_msg],
                "error": err_msg,
            }
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)

    def run_backup(self) -> dict[str, Any]:
        """Выполняет синхронный бэкап активных БД (Rustic инкрементально или legacy OpenDAL/AES)."""
        with self._lock:
            now_dt = datetime.now(timezone.utc)
            ts_label = now_dt.strftime("%Y%m%dT%H%M%SZ")
            ran_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

            if self._use_rustic():
                return self._run_rustic_backup(ran_iso=ran_iso)

            created: list[dict[str, Any]] = []
            errors: list[str] = []

            if self._sqlite_active():
                try:
                    created.append(self._backup_sqlite(ts_label))
                except Exception as exc:
                    errors.append(f"sqlite: {exc}")

            if self._teacher_agent_sqlite_active():
                try:
                    created.append(self._backup_teacher_agent_sqlite(ts_label))
                except Exception as exc:
                    errors.append(f"teacher_agent_sqlite: {exc}")

            if self._pg_active():
                try:
                    created.append(self._backup_postgres(ts_label))
                except Exception as exc:
                    errors.append(f"postgres: {exc}")

            s3_uploaded_count = 0
            if self.config.s3_configured:
                for item in created:
                    try:
                        s3_info = self._upload_to_s3(item)
                        item.update(s3_info)
                        if s3_info.get("s3Uploaded"):
                            s3_uploaded_count += 1
                            self._s3_uploads_total += 1
                            self._last_s3_upload_at = ran_iso
                            self._last_s3_key = str(s3_info.get("s3Key") or "")
                    except Exception as exc:
                        item["s3Uploaded"] = False
                        errors.append(f"s3({item.get('engine')}): {exc}")

            pruned = self._prune_old_backups(time.time())
            if created:
                self._last_backup_at = ran_iso
                self._last_backup_epoch = time.time()
                self._last_file = created[-1]["file"]
            self._last_error = "; ".join(errors) if errors else None
            return {
                "ok": not errors,
                "ranAt": ran_iso,
                "backupEngine": LEGACY_ENGINE_NAME,
                "created": created,
                "s3UploadedCount": s3_uploaded_count,
                "prunedCount": pruned,
                "errors": errors,
                "error": self._last_error,
            }

    def _get_rustic_version(self) -> str | None:
        if self._rustic_version is not None:
            return self._rustic_version
        rustic_bin = self._rustic_binary()
        if not rustic_bin:
            return None
        try:
            proc = subprocess.run([rustic_bin, "--version"], capture_output=True, text=True, timeout=5, check=False)
            if proc.returncode == 0:
                self._rustic_version = proc.stdout.strip().splitlines()[0].strip()
        except Exception:
            return None
        return self._rustic_version

    def status(self) -> dict[str, Any]:
        archives = self._list_archives()
        recent = []
        total_bytes = 0
        for p in archives:
            sz = int(p.stat().st_size)
            total_bytes += sz
            if len(recent) < 10:
                recent.append(
                    {
                        "file": p.name,
                        "encrypted": p.name.endswith(".enc"),
                        "sizeBytes": sz,
                        "createdAt": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).strftime(
                            "%Y-%m-%dT%H:%M:%SZ"
                        ),
                    }
                )
        use_rustic = self._use_rustic()
        rustic_bin = self._rustic_binary()
        if use_rustic:
            repo_dir = (self.backup_dir / "rustic-repo").resolve()
            if not self.config.s3_configured and repo_dir.is_dir():
                total_bytes = sum(int(f.stat().st_size) for f in repo_dir.rglob("*") if f.is_file())
        last_at = self._last_backup_at or (recent[0]["createdAt"] if recent else None)
        last_file = self._last_file or (recent[0]["file"] if recent else None)
        return {
            "enabled": bool(self.config.enabled),
            "backupEngine": RUSTIC_ENGINE_NAME if use_rustic else LEGACY_ENGINE_NAME,
            "rusticAvailable": bool(rustic_bin),
            "rusticVersion": self._get_rustic_version() if rustic_bin else None,
            "rusticRepo": self._rustic_repo_display() if use_rustic else None,
            "lastSnapshotId": self._last_snapshot_id,
            "snapshotsCount": self._snapshots_count if self._snapshots_count is not None else 0,
            "backupDir": str(self.backup_dir),
            "intervalHours": int(self.config.interval_hours),
            "retentionDays": int(self.config.retention_days),
            "encryptionEnabled": bool(self.config.encryption_enabled),
            "s3Configured": bool(self.config.s3_configured),
            "s3Engine": RUSTIC_ENGINE_NAME if use_rustic else STORAGE_ENGINE_NAME,
            "s3Bucket": self.config.s3_bucket,
            "s3Prefix": self.config.s3_prefix,
            "s3RequireEncryption": bool(self.config.s3_require_encryption),
            "s3UploadsTotal": int(self._s3_uploads_total),
            "lastS3UploadAt": self._last_s3_upload_at,
            "lastS3Key": self._last_s3_key,
            "sqliteActive": self._sqlite_active(),
            "teacherAgentSqliteActive": self._teacher_agent_sqlite_active(),
            "pgDumpActive": self._pg_active(),
            "filesCount": self._snapshots_count if (use_rustic and self._snapshots_count is not None) else len(archives),
            "totalBytes": total_bytes,
            "lastBackupAt": last_at,
            "lastFile": last_file,
            "lastError": self._last_error,
            "recentFiles": recent,
        }


__all__ = [
    "BackupManager",
    "LEGACY_ENGINE_NAME",
    "RUSTIC_ENGINE_NAME",
    "decrypt_file_aes256",
    "encrypt_file_aes256",
    "resolve_rustic_binary",
]
