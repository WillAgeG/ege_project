"""Презентации, PDF, сгенерированные файлы, стенд и трассы — PostgreSQL-миксин для `TeacherAgentStore`."""

from __future__ import annotations

from pathlib import Path
from typing import Any
import uuid

from .store_common import (
    _dump_json,
    _parse_json,
    _utc_iso,
)


class _StoreArtifactsMixin:
    @staticmethod
    def _row_to_presentation(row: dict[str, Any]) -> dict[str, Any]:
        keys = row.keys()
        return {
            "id": row["id"],
            "draftId": row["draft_id"],
            "courseId": row["course_id"],
            "ownerId": row["owner_id"] if "owner_id" in keys and row["owner_id"] else "demo-teacher",
            "groupName": row["group_name"],
            "topic": row["topic"],
            "filename": row["filename"],
            "filePath": row["file_path"],
            "slides": _parse_json(row["slides_json"], []),
            "sources": _parse_json(row["sources_json"], []),
            "createdAt": row["created_at"],
        }

    def save_presentation(
        self,
        *,
        pres_id: str | None = None,
        draft_id: str | None = None,
        course_id: str,
        group_name: str,
        topic: str,
        filename: str,
        file_path: str | Path,
        slides: list[dict[str, Any]] = (),
        sources: list[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        pid = (pres_id or f"pptx-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_presentations (
                    id, draft_id, course_id, group_name, topic, filename,
                    file_path, slides_json, sources_json, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    pid,
                    draft_id,
                    course_id,
                    group_name.strip(),
                    topic.strip(),
                    filename,
                    str(file_path),
                    _dump_json(list(slides)),
                    _dump_json(list(sources)),
                    now,
                ),
            )
            pres = self.get_presentation(pid)
            assert pres is not None
            return pres

    def get_presentation(self, pres_id: str) -> dict[str, Any] | None:
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT p.*, c.owner_id AS owner_id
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
            clauses.append("c.owner_id = %s")
            params.append(owner_id)
        if course_id:
            clauses.append("p.course_id = %s")
            params.append(course_id)
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connection() as conn:
            rows = conn.execute(
                f"""
                SELECT p.*, c.owner_id AS owner_id
                FROM ta_presentations p
                JOIN ta_courses c ON c.id = p.course_id
                {where_sql}
                ORDER BY p.created_at DESC
                """,
                params,
            ).fetchall()
            return [self._row_to_presentation(r) for r in rows]

    # ── PDF-документы ───────────────────────────────────────────────────────────

    @staticmethod
    def _row_to_pdf_document(row: dict[str, Any]) -> dict[str, Any]:
        doc_id = row["id"]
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
            "sources": _parse_json(row["sources_json"], []),
            "createdAt": row["created_at"],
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
        sources: list[dict[str, Any]] = (),
    ) -> dict[str, Any]:
        pid = (pdf_id or f"pdf-{uuid.uuid4().hex[:8]}").strip()
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_pdf_documents (
                    id, owner_id, course_id, title, subtitle, filename,
                    file_path, page_count, size_bytes, sources_json, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                    _dump_json(list(sources)),
                    now,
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
        fid = row["id"]
        ext = str(row["ext"] or "").strip().lower()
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
            "previewable": ext in cls._PREVIEWABLE_EXTS,
            "createdAt": row["created_at"],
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
    ) -> dict[str, Any]:
        fid = (file_id or f"file-{uuid.uuid4().hex[:8]}").strip()
        clean_name = Path(str(filename or "file.bin")).name or "file.bin"
        clean_ext = str(ext or "").strip().lower().lstrip(".")
        if not clean_ext and "." in clean_name:
            clean_ext = clean_name.rsplit(".", 1)[-1].lower()
        now = _utc_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO ta_generated_files (
                    id, owner_id, session_id, title, filename, ext,
                    mime_type, file_path, size_bytes, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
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
                    now,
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
