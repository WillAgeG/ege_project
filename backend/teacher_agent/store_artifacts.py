"""Презентации, PDF, сгенерированные файлы, стенд и трассы — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import uuid

from .artifact_storage import (
    DEFAULT_ARTIFACTS_RETENTION_DAYS,
    compute_days_left,
    format_utc_iso,
    is_artifact_expired,
    normalize_artifact_kind,
    normalize_expires_at,
    parse_utc_iso,
)
from .office_preview import is_previewable_office_file
from .store_common import (
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StoreArtifactsMixin:
    @staticmethod
    def _row_to_presentation(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        pid = row["id"]
        expires_at = str(row["expires_at"] or "") if "expires_at" in keys else ""
        expired_at = str(row["expired_at"] or "") if "expired_at" in keys else ""
        s3_key = str(row["s3_key"] or "") if "s3_key" in keys else ""
        storage_driver = (
            str(row["storage_driver"] or "") if "storage_driver" in keys else ""
        ) or ("s3" if s3_key else "local")
        meta_exp = {"expiresAt": expires_at, "expiredAt": expired_at}
        return {
            "id": pid,
            "draftId": row["draft_id"],
            "courseId": row["course_id"],
            "ownerId": row["owner_id"] if "owner_id" in keys and row["owner_id"] else "demo-teacher",
            "groupName": row["group_name"],
            "topic": row["topic"],
            "filename": row["filename"],
            "filePath": row["file_path"],
            "sizeBytes": int(row["size_bytes"] or 0) if "size_bytes" in keys else 0,
            "s3Bucket": str(row["s3_bucket"] or "") if "s3_bucket" in keys else "",
            "s3Key": s3_key,
            "storageDriver": storage_driver,
            "slides": _parse_json(row["slides_json"], []),
            "sources": _parse_json(row["sources_json"], []),
            "createdAt": row["created_at"],
            "expiresAt": expires_at,
            "expiredAt": expired_at,
            "expired": is_artifact_expired(meta_exp),
            "daysLeft": compute_days_left(expires_at),
            "downloadUrl": f"/api/teacher-agent/presentations/{pid}/download",
        }

    def save_presentation(
        self,
        *,
        pres_id: str | None = None,
        draft_id: str | None = None,
        owner_id: str = "",
        course_id: str,
        group_name: str,
        topic: str,
        filename: str,
        file_path: str | Path,
        size_bytes: int = 0,
        s3_bucket: str = "",
        s3_key: str = "",
        storage_driver: str = "local",
        expires_at: str | None = None,
        retention_days: int = DEFAULT_ARTIFACTS_RETENTION_DAYS,
        slides: list[dict[str, Any]] = (),
        sources: list[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        pid = (pres_id or f"pptx-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        eff_expires_at = normalize_expires_at(
            expires_at,
            created_at_iso=now,
            retention_days=retention_days,
        )
        eff_s3_bucket = str(s3_bucket or "").strip()
        eff_s3_key = str(s3_key or "").strip()
        eff_driver = (
            str(storage_driver or "").strip().lower()
            or ("s3" if eff_s3_key else "local")
        )
        eff_owner = str(owner_id or "").strip()
        with self.transaction() as conn:
            if not eff_owner and course_id:
                c_row = conn.execute(
                    "SELECT owner_id FROM ta_courses WHERE id = %s",
                    (course_id,),
                ).fetchone()
                if c_row and c_row.get("owner_id"):
                    eff_owner = str(c_row["owner_id"]).strip()
            conn.execute(
                """
                INSERT INTO ta_presentations (
                    id, draft_id, owner_id, course_id, group_name, topic, filename,
                    file_path, size_bytes, s3_bucket, s3_key, storage_driver,
                    slides_json, sources_json, created_at, expires_at, expired_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    pid,
                    draft_id,
                    eff_owner,
                    course_id,
                    group_name.strip(),
                    topic.strip(),
                    filename,
                    str(file_path),
                    max(0, int(size_bytes or 0)),
                    eff_s3_bucket,
                    eff_s3_key,
                    eff_driver,
                    _dump_json(list(slides)),
                    _dump_json(list(sources)),
                    now,
                    eff_expires_at,
                    "",
                ),
            )
            pres = self.get_presentation(pid)
            assert pres is not None
            return pres

    def get_presentation(self, pres_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT p.*, COALESCE(NULLIF(p.owner_id, ''), c.owner_id) AS owner_id
                FROM ta_presentations p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                WHERE p.id = %s
                """,
                (pres_id,),
            ).fetchone()
            return self._row_to_presentation(row) if row else None

    def list_presentations(
        self,
        course_id: str | None = None,
        *,
        owner_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if owner_id is not None:
            clauses.append("COALESCE(NULLIF(p.owner_id, ''), c.owner_id) = %s")
            params.append(owner_id)
        if course_id:
            clauses.append("p.course_id = %s")
            params.append(course_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT p.*, COALESCE(NULLIF(p.owner_id, ''), c.owner_id) AS owner_id
                FROM ta_presentations p
                LEFT JOIN ta_courses c ON c.id = p.course_id
                {where_sql}
                ORDER BY p.created_at DESC
                """,
                params,
            ).fetchall()
            return [self._row_to_presentation(r) for r in rows]

    # ── PDF-документы ───────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_pdf_document(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        doc_id = row["id"]
        expires_at = str(row["expires_at"] or "") if "expires_at" in keys else ""
        expired_at = str(row["expired_at"] or "") if "expired_at" in keys else ""
        s3_key = str(row["s3_key"] or "") if "s3_key" in keys else ""
        storage_driver = (
            str(row["storage_driver"] or "") if "storage_driver" in keys else ""
        ) or ("s3" if s3_key else "local")
        meta_exp = {"expiresAt": expires_at, "expiredAt": expired_at}
        return {
            "id": doc_id,
            "pdfId": doc_id,
            "ownerId": row["owner_id"] or "demo-teacher",
            "courseId": row["course_id"] or None,
            "title": row["title"],
            "subtitle": row["subtitle"] or "",
            "filename": row["filename"],
            "filePath": row["file_path"],
            "pageCount": int(row["page_count"] or 1),
            "sizeBytes": int(row["size_bytes"] or 0),
            "s3Bucket": str(row["s3_bucket"] or "") if "s3_bucket" in keys else "",
            "s3Key": s3_key,
            "storageDriver": storage_driver,
            "sources": _parse_json(row["sources_json"], []),
            "createdAt": row["created_at"],
            "expiresAt": expires_at,
            "expiredAt": expired_at,
            "expired": is_artifact_expired(meta_exp),
            "daysLeft": compute_days_left(expires_at),
            "downloadUrl": f"/api/teacher-agent/pdfs/{doc_id}/download",
        }

    def save_pdf_document(
        self,
        *,
        pdf_id: str | None = None,
        owner_id: str = "demo-teacher",
        course_id: str | None = None,
        title: str,
        subtitle: str = "",
        filename: str,
        file_path: str | Path,
        page_count: int = 1,
        size_bytes: int = 0,
        s3_bucket: str = "",
        s3_key: str = "",
        storage_driver: str = "local",
        expires_at: str | None = None,
        retention_days: int = DEFAULT_ARTIFACTS_RETENTION_DAYS,
        sources: list[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        pid = (pdf_id or f"pdf-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        eff_expires_at = normalize_expires_at(
            expires_at,
            created_at_iso=now,
            retention_days=retention_days,
        )
        eff_s3_bucket = str(s3_bucket or "").strip()
        eff_s3_key = str(s3_key or "").strip()
        eff_driver = (
            str(storage_driver or "").strip().lower()
            or ("s3" if eff_s3_key else "local")
        )
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_pdf_documents (
                    id, owner_id, course_id, title, subtitle, filename,
                    file_path, page_count, size_bytes, s3_bucket, s3_key, storage_driver,
                    sources_json, created_at, expires_at, expired_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    pid,
                    str(owner_id or "demo-teacher").strip() or "demo-teacher",
                    str(course_id).strip() if course_id else None,
                    str(title or "Документ").strip() or "Документ",
                    str(subtitle or "").strip(),
                    str(filename or "document.pdf").strip() or "document.pdf",
                    str(file_path),
                    max(1, int(page_count or 1)),
                    max(0, int(size_bytes or 0)),
                    eff_s3_bucket,
                    eff_s3_key,
                    eff_driver,
                    _dump_json(list(sources)),
                    now,
                    eff_expires_at,
                    "",
                ),
            )
            doc = self.get_pdf_document(pid)
            assert doc is not None
            return doc

    def get_pdf_document(self, pdf_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_pdf_documents WHERE id = %s",
                (str(pdf_id or "").strip(),),
            ).fetchone()
            return self._row_to_pdf_document(row) if row else None

    def list_pdf_documents(
        self,
        owner_id: str | None = None,
        *,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        eff_limit = max(1, min(int(limit or 50), 200))
        with self.connection() as conn:
            if owner_id is not None:
                rows = conn.execute(
                    "SELECT * FROM ta_pdf_documents WHERE owner_id = %s ORDER BY created_at DESC LIMIT %s",
                    (owner_id, eff_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ta_pdf_documents ORDER BY created_at DESC LIMIT %s",
                    (eff_limit,),
                ).fetchall()
            return [self._row_to_pdf_document(r) for r in rows]

    # ── Универсальные сгенерированные файлы (DOCX/XLSX/PPTX/PDF/MD/MP4/и др.) ───

    _PREVIEWABLE_EXTS = frozenset({
        "pdf", "png", "jpg", "jpeg", "webp", "gif", "svg",
        "mp4", "webm", "mp3", "wav", "ogg",
        "txt", "md", "html", "json", "csv",
    })

    @classmethod
    def _row_to_generated_file(cls, row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        fid = row["id"]
        ext = str(row["ext"] or "").strip().lower()
        expires_at = str(row["expires_at"] or "") if "expires_at" in keys else ""
        expired_at = str(row["expired_at"] or "") if "expired_at" in keys else ""
        s3_key = str(row["s3_key"] or "") if "s3_key" in keys else ""
        storage_driver = (
            str(row["storage_driver"] or "") if "storage_driver" in keys else ""
        ) or ("s3" if s3_key else "local")
        meta_exp = {"expiresAt": expires_at, "expiredAt": expired_at}
        return {
            "id": fid,
            "fileId": fid,
            "ownerId": row["owner_id"] or "demo-teacher",
            "sessionId": row["session_id"] or None,
            "title": row["title"],
            "filename": row["filename"],
            "ext": ext,
            "mimeType": row["mime_type"] or "application/octet-stream",
            "sizeBytes": int(row["size_bytes"] or 0),
            "s3Bucket": str(row["s3_bucket"] or "") if "s3_bucket" in keys else "",
            "s3Key": s3_key,
            "storageDriver": storage_driver,
            "previewable": ext in cls._PREVIEWABLE_EXTS,
            "createdAt": row["created_at"],
            "expiresAt": expires_at,
            "expiredAt": expired_at,
            "expired": is_artifact_expired(meta_exp),
            "daysLeft": compute_days_left(expires_at),
            "downloadUrl": f"/api/teacher-agent/files/{fid}/download",
            "filePath": row["file_path"],
        }

    def save_generated_file(
        self,
        *,
        file_id: str | None = None,
        owner_id: str = "demo-teacher",
        session_id: str | None = None,
        title: str = "",
        filename: str,
        ext: str = "",
        mime_type: str = "application/octet-stream",
        file_path: str | Path,
        size_bytes: int = 0,
        s3_bucket: str = "",
        s3_key: str = "",
        storage_driver: str = "local",
        expires_at: str | None = None,
        retention_days: int = DEFAULT_ARTIFACTS_RETENTION_DAYS,
    ) -> dict[str, Any]:
        fid = (file_id or f"file-{uuid.uuid4().hex[:8]}").strip()
        clean_name = Path(str(filename or "file.bin")).name or "file.bin"
        clean_ext = str(ext or "").strip().lower().lstrip(".")
        if not clean_ext and "." in clean_name:
            clean_ext = clean_name.rsplit(".", 1)[-1].lower()
        now = _utc_iso()
        eff_expires_at = normalize_expires_at(
            expires_at,
            created_at_iso=now,
            retention_days=retention_days,
        )
        eff_s3_bucket = str(s3_bucket or "").strip()
        eff_s3_key = str(s3_key or "").strip()
        eff_driver = (
            str(storage_driver or "").strip().lower()
            or ("s3" if eff_s3_key else "local")
        )
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_generated_files (
                    id, owner_id, session_id, title, filename, ext,
                    mime_type, file_path, size_bytes, s3_bucket, s3_key, storage_driver,
                    created_at, expires_at, expired_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    fid,
                    str(owner_id or "demo-teacher").strip() or "demo-teacher",
                    str(session_id).strip() if session_id else None,
                    str(title or clean_name).strip() or clean_name,
                    clean_name,
                    clean_ext,
                    str(mime_type or "application/octet-stream").strip() or "application/octet-stream",
                    str(file_path),
                    max(0, int(size_bytes or 0)),
                    eff_s3_bucket,
                    eff_s3_key,
                    eff_driver,
                    now,
                    eff_expires_at,
                    "",
                ),
            )
            rec = self.get_generated_file(fid)
            assert rec is not None
            return rec

    def get_generated_file(self, file_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ta_generated_files WHERE id = %s",
                (str(file_id or "").strip(),),
            ).fetchone()
            return self._row_to_generated_file(row) if row else None

    def list_generated_files(
        self,
        owner_id: str | None = None,
        *,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        eff_limit = max(1, min(int(limit or 50), 200))
        with self.connection() as conn:
            if owner_id is not None:
                rows = conn.execute(
                    "SELECT * FROM ta_generated_files WHERE owner_id = %s ORDER BY created_at DESC LIMIT %s",
                    (owner_id, eff_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM ta_generated_files ORDER BY created_at DESC LIMIT %s",
                    (eff_limit,),
                ).fetchall()
            return [self._row_to_generated_file(r) for r in rows]

    # ── Единый реестр сгенерированных ИИ-артефактов (30-дневное хранение) ─────────

    def list_user_artifacts(
        self,
        owner_id: str,
        *,
        kind: str = "all",
        query: str = "",
        include_expired: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clean_owner = str(owner_id or "").strip()
        if not clean_owner:
            return []
        clean_kind = str(kind or "all").strip().lower()
        if clean_kind not in {"all", "pdf", "presentation", "file"}:
            clean_kind = "all"
        q_low = str(query or "").strip().lower()
        eff_limit = max(1, min(int(limit or 100), 2000))
        items: list[dict[str, Any]] = []

        exp_clause = "" if include_expired else " AND expired_at = ''"
        exp_pres_clause = "" if include_expired else " AND p.expired_at = ''"

        with self.connection() as conn:
            if clean_kind in {"all", "pdf"}:
                pdf_rows = conn.execute(
                    f"SELECT * FROM ta_pdf_documents WHERE owner_id = %s{exp_clause} ORDER BY created_at DESC LIMIT %s",
                    (clean_owner, eff_limit),
                ).fetchall()
                for r in pdf_rows:
                    d = self._row_to_pdf_document(r)
                    if not include_expired and d["expired"]:
                        continue
                    items.append({
                        "id": d["id"],
                        "kind": "pdf",
                        "title": d["title"] or d["filename"],
                        "subtitle": d["subtitle"] or "",
                        "filename": d["filename"],
                        "ext": "pdf",
                        "mimeType": "application/pdf",
                        "sizeBytes": int(d["sizeBytes"] or 0),
                        "pageCount": int(d["pageCount"] or 1),
                        "slideCount": 0,
                        "courseId": d["courseId"],
                        "sessionId": None,
                        "storageDriver": d["storageDriver"],
                        "createdAt": d["createdAt"],
                        "expiresAt": d["expiresAt"],
                        "daysLeft": d["daysLeft"],
                        "expired": bool(d["expired"]),
                        "previewable": True,
                        "downloadUrl": d["downloadUrl"],
                        "previewManifestUrl": f"/api/teacher-agent/pdfs/{d['id']}/preview",
                    })

            if clean_kind in {"all", "presentation"}:
                pres_rows = conn.execute(
                    f"""
                    SELECT p.*, c.owner_id AS owner_id, c.title AS course_title
                    FROM ta_presentations p
                    JOIN ta_courses c ON c.id = p.course_id
                    WHERE c.owner_id = %s{exp_pres_clause}
                    ORDER BY p.created_at DESC
                    LIMIT %s
                    """,
                    (clean_owner, eff_limit),
                ).fetchall()
                for r in pres_rows:
                    p = self._row_to_presentation(r)
                    if not include_expired and p["expired"]:
                        continue
                    course_title = str(r.get("course_title") or "").strip()
                    grp_name = str(p.get("groupName") or "").strip()
                    sub_parts = [x for x in (course_title, grp_name) if x]
                    slides = p.get("slides") or []
                    items.append({
                        "id": p["id"],
                        "kind": "presentation",
                        "title": p["topic"] or p["filename"],
                        "subtitle": " · ".join(sub_parts),
                        "filename": p["filename"],
                        "ext": "pptx",
                        "mimeType": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
                        "sizeBytes": int(p["sizeBytes"] or 0),
                        "pageCount": 0,
                        "slideCount": len(slides) if isinstance(slides, list) else 0,
                        "courseId": p["courseId"],
                        "sessionId": None,
                        "storageDriver": p["storageDriver"],
                        "createdAt": p["createdAt"],
                        "expiresAt": p["expiresAt"],
                        "daysLeft": p["daysLeft"],
                        "expired": bool(p["expired"]),
                        "previewable": True,
                        "downloadUrl": p["downloadUrl"],
                        "previewManifestUrl": f"/api/teacher-agent/presentations/{p['id']}/preview",
                    })

            if clean_kind in {"all", "file"}:
                gen_rows = conn.execute(
                    f"SELECT * FROM ta_generated_files WHERE owner_id = %s{exp_clause} ORDER BY created_at DESC LIMIT %s",
                    (clean_owner, eff_limit),
                ).fetchall()
                for r in gen_rows:
                    g = self._row_to_generated_file(r)
                    if not include_expired and g["expired"]:
                        continue
                    fname = str(g["filename"] or "")
                    office_prev = is_previewable_office_file(Path(fname))
                    items.append({
                        "id": g["id"],
                        "kind": "file",
                        "title": g["title"] or fname,
                        "subtitle": "",
                        "filename": fname,
                        "ext": g["ext"] or Path(fname).suffix.lstrip(".").lower(),
                        "mimeType": g["mimeType"],
                        "sizeBytes": int(g["sizeBytes"] or 0),
                        "pageCount": 0,
                        "slideCount": 0,
                        "courseId": None,
                        "sessionId": g["sessionId"],
                        "storageDriver": g["storageDriver"],
                        "createdAt": g["createdAt"],
                        "expiresAt": g["expiresAt"],
                        "daysLeft": g["daysLeft"],
                        "expired": bool(g["expired"]),
                        "previewable": bool(g["previewable"] or office_prev),
                        "downloadUrl": g["downloadUrl"],
                        "previewManifestUrl": (
                            f"/api/teacher-agent/generated-files/{g['id']}/preview"
                            if office_prev
                            else None
                        ),
                    })

        if q_low:
            items = [
                it for it in items
                if q_low in f"{it.get('title', '')} {it.get('subtitle', '')} {it.get('filename', '')}".lower()
            ]

        items.sort(key=lambda it: str(it.get("createdAt") or ""), reverse=True)
        return items[:eff_limit]

    def count_user_artifacts(self, owner_id: str) -> dict[str, int]:
        items = self.list_user_artifacts(owner_id, kind="all", include_expired=False, limit=2000)
        counts = {
            "all": len(items),
            "pdf": 0,
            "presentation": 0,
            "file": 0,
            "totalSizeBytes": 0,
        }
        for it in items:
            k = str(it.get("kind") or "")
            if k in counts:
                counts[k] += 1
            counts["totalSizeBytes"] += max(0, int(it.get("sizeBytes") or 0))
        return counts

    def delete_user_artifact(self, owner_id: str, kind: str, item_id: str) -> dict[str, Any] | None:
        clean_kind = str(kind or "").strip().lower()
        clean_id = str(item_id or "").strip()
        if clean_kind not in {"pdf", "presentation", "file"}:
            raise ValueError(f"Неизвестный тип артефакта: {kind}")
        if clean_kind == "pdf":
            item = self.get_pdf_document(clean_id)
            table = "ta_pdf_documents"
        elif clean_kind == "presentation":
            item = self.get_presentation(clean_id)
            table = "ta_presentations"
        else:
            item = self.get_generated_file(clean_id)
            table = "ta_generated_files"

        if item is None:
            return None
        if str(item.get("ownerId") or "") != str(owner_id or "").strip():
            raise PermissionError("Нет прав доступа к этому файлу.")

        with self.transaction() as conn:
            conn.execute(f"DELETE FROM {table} WHERE id = %s", (clean_id,))
        return item

    def list_expired_artifacts(
        self,
        *,
        now_iso: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        now_dt = parse_utc_iso(now_iso) if now_iso else None
        cutoff_iso = format_utc_iso(now_dt)
        eff_limit = max(1, min(int(limit or 200), 1000))
        out: list[dict[str, Any]] = []
        with self.connection() as conn:
            for k, tbl in (
                ("pdf", "ta_pdf_documents"),
                ("presentation", "ta_presentations"),
                ("file", "ta_generated_files"),
            ):
                rows = conn.execute(
                    f"""
                    SELECT id, s3_bucket, s3_key, file_path, expires_at, expired_at
                    FROM {tbl}
                    WHERE expires_at != '' AND expired_at = '' AND expires_at <= %s
                    ORDER BY expires_at ASC
                    LIMIT %s
                    """,
                    (cutoff_iso, eff_limit),
                ).fetchall()
                for r in rows:
                    if not is_artifact_expired(
                        {"expiresAt": r.get("expires_at"), "expiredAt": r.get("expired_at")},
                        now=now_dt,
                    ):
                        continue
                    out.append({
                        "kind": k,
                        "id": r["id"],
                        "s3Bucket": str(r.get("s3_bucket") or ""),
                        "s3Key": str(r.get("s3_key") or ""),
                        "filePath": str(r.get("file_path") or ""),
                        "expiresAt": str(r.get("expires_at") or ""),
                    })
        out.sort(key=lambda x: str(x.get("expiresAt") or ""))
        return out[:eff_limit]

    def mark_artifact_expired(
        self,
        kind: str,
        item_id: str,
        *,
        now_iso: str | None = None,
    ) -> None:
        clean_kind = normalize_artifact_kind(kind)
        if clean_kind == "pdf":
            table = "ta_pdf_documents"
        elif clean_kind == "presentation":
            table = "ta_presentations"
        else:
            table = "ta_generated_files"
        eff_now = format_utc_iso(parse_utc_iso(now_iso)) if now_iso else format_utc_iso()
        with self.transaction() as conn:
            conn.execute(
                f"UPDATE {table} SET expired_at = %s, s3_bucket = '', s3_key = '', file_path = '' WHERE id = %s",
                (eff_now, str(item_id or "").strip()),
            )

    # ── Состояние стенда и аудит-журнал без ПДн/текстов ─────────────────────────

    def get_stand_state(self) -> dict[str, str]:
        with self.connection() as conn:
            rows = conn.execute("SELECT key, value FROM ta_stand_state").fetchall()
            return {row["key"]: row["value"] for row in rows}

    def set_stand_flag(self, key: str, value: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_stand_state (key, value) VALUES (%s, %s)
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """,
                (str(key), str(value)),
            )

    def record_trace(
        self,
        *,
        request_id: str,
        trace_id: str,
        tool_name: str,
        status: str,
        duration_ms: int,
        source_refs: list[str] | tuple[str, ...] = (),
        owner_id: str = "demo-teacher",
    ) -> dict[str, Any]:
        """Фиксирует трассу инструмента строго без текстов, ПДн и секретов (п. 4 ТЗ)."""
        tid = f"tr-{uuid.uuid4().hex[:8]}"
        now = _utc_iso()
        refs = [str(r)[:120] for r in source_refs if str(r).strip()]
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_trace_logs (
                    id, owner_id, request_id, trace_id, tool_name, status, duration_ms, source_refs_json, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (tid, str(owner_id), str(request_id), str(trace_id), str(tool_name), str(status), int(duration_ms), _dump_json(refs), now),
            )
            row = conn.execute("SELECT * FROM ta_trace_logs WHERE id = %s", (tid,)).fetchone()
            assert row is not None
            return {
                "id": row["id"],
                "ownerId": row["owner_id"],
                "requestId": row["request_id"],
                "traceId": row["trace_id"],
                "toolName": row["tool_name"],
                "status": row["status"],
                "durationMs": int(row["duration_ms"]),
                "sourceRefs": _parse_json(row["source_refs_json"], []),
                "createdAt": row["created_at"],
            }

    def list_traces(self, limit: int = 50, *, owner_id: str | None = None) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        where_sql = "WHERE owner_id = %s" if owner_id is not None else ""
        params: tuple[Any, ...] = (owner_id, lim) if owner_id is not None else (lim,)
        with self.connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM ta_trace_logs {where_sql} ORDER BY created_at DESC, id DESC LIMIT %s",
                params,
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "ownerId": row["owner_id"],
                    "requestId": row["request_id"],
                    "traceId": row["trace_id"],
                    "toolName": row["tool_name"],
                    "status": row["status"],
                    "durationMs": int(row["duration_ms"]),
                    "sourceRefs": _parse_json(row["source_refs_json"], []),
                    "createdAt": row["created_at"],
                }
                for row in rows
            ]
