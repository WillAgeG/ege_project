"""Тесты 30-дневного хранения сгенерированных ИИ-артефактов в S3/OpenDAL, доступа и автоочистки."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import datetime, timezone
from functools import partial
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from backend.config import MediaConfig, Settings
from backend.main import create_app
from backend.media_storage import MediaStorageError
from backend.teacher_agent.artifact_storage import (
    ArtifactStorageBridge,
    build_artifact_object_key,
    compute_days_left,
    compute_expires_at,
    is_artifact_expired,
    parse_utc_iso,
)
from backend.teacher_agent.pdf_export import build_document_pdf
from tests.pg_test_utils import get_test_pg_url


class _FakeS3Storage:
    """In-memory имитация S3-драйвера `OpenDALObjectStorage` для проверки ключевых путей."""

    driver = "s3"
    engine = "fake-s3"

    def __init__(self, bucket: str = "vektor-media") -> None:
        self.cfg = MediaConfig(
            storage="s3",
            s3_endpoint_url="https://s3.example.test",
            s3_access_key_id="ak",
            s3_secret_access_key="sk",
            s3_bucket_diplomas=bucket,
            s3_bucket_artifacts=bucket,
        )
        self.objects: dict[tuple[str, str], bytes] = {}
        self.content_types: dict[tuple[str, str], str] = {}
        self.deleted: list[tuple[str, str]] = []

    async def put_object(self, bucket: str, key: str, data: bytes, content_type: str = "") -> dict[str, Any]:
        self.objects[(bucket, key)] = bytes(data)
        self.content_types[(bucket, key)] = content_type
        return {"driver": "s3", "bucket": bucket, "objectKey": key, "sizeBytes": len(data)}

    async def get_object(self, bucket: str, key: str) -> bytes:
        if (bucket, key) not in self.objects:
            raise MediaStorageError("media_not_found", "Файл не найден в хранилище.", 404)
        return self.objects[(bucket, key)]

    async def iter_object(self, bucket: str, key: str, *, chunk_size: int = 8192) -> AsyncIterator[bytes]:
        if (bucket, key) not in self.objects:
            raise MediaStorageError("media_not_found", "Файл не найден в хранилище.", 404)
        data = self.objects[(bucket, key)]
        for idx in range(0, len(data), max(1, chunk_size)):
            yield data[idx : idx + chunk_size]

    async def delete_object(self, bucket: str, key: str) -> None:
        self.objects.pop((bucket, key), None)
        self.deleted.append((bucket, key))


def _make_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TEACHER_AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("MEDIA_STORAGE", "local")
    monkeypatch.setenv("MEDIA_LOCAL_DIR", str(tmp_path / "media_root"))
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "k-test")
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "artifacts_s3"),
        env="development",
        dev_demo_mode=False,
    )
    return create_app(settings)


def _register(client: TestClient, username: str) -> str:
    r = client.post(
        "/api/auth/register",
        json={"username": username, "password": "secret123", "displayName": username, "role": "tutor"},
    )
    assert r.status_code == 200, r.text
    return f"user-{int(r.json()['user']['id'])}"


def test_artifact_key_sanitization_and_retention_helpers() -> None:
    key = build_artifact_object_key(
        "user-42",
        "pdf",
        "pdf-1234abcd",
        "../Конспект занятия по ЕГЭ №1.pdf",
    )
    assert key.startswith("ta-artifacts/user-42/pdfs/pdf-1234abcd-")
    assert key.endswith(".pdf")
    assert ".." not in key
    assert key.isascii()

    created = "2026-12-01T10:00:00+00:00"
    exp = compute_expires_at(created, 30)
    assert exp == "2026-12-31T10:00:00Z"
    assert not is_artifact_expired({"expiresAt": exp}, now=parse_utc_iso("2026-12-15T10:00:00Z"))
    assert is_artifact_expired({"expiresAt": exp}, now=parse_utc_iso("2026-12-31T10:00:00Z"))
    assert compute_days_left(exp, now=parse_utc_iso("2026-12-30T10:00:00Z")) == 1
    assert compute_days_left(exp, now=parse_utc_iso("2027-01-05T10:00:00Z")) == 0


def test_end_to_end_s3_upload_download_preview_filter_isolation_delete_and_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TA_ARTIFACTS_RETENTION_DAYS", "30")
    app = _make_app(tmp_path, monkeypatch)

    with TestClient(app) as client_a, TestClient(app) as client_b:
        owner_a = _register(client_a, "art_teacher_a")
        _register(client_b, "art_teacher_b")

        store = app.state.teacher_agent_store
        tools = app.state.teacher_agent_tools
        cfg = app.state.teacher_agent_config
        sched = app.state.scheduler

        # 1. OpenDAL local driver: при export_pdf временный файл переносится в OpenDAL, а на teacher_presentations/pdfs удаляется
        pdf_res = tools.export_pdf(
            owner_id=owner_a,
            title="Локальный тест PDF",
            content_md="# Заголовок\n\nТекст конспекта.",
            filename="konspekt.pdf",
        )
        assert pdf_res["ok"] is True
        local_pdf_id = pdf_res["pdfDocument"]["id"]
        assert pdf_res["pdfDocument"]["storageDriver"] == "local"
        assert "filePath" not in pdf_res["pdfDocument"]
        assert "s3Bucket" not in pdf_res["pdfDocument"]
        assert "s3Key" not in pdf_res["pdfDocument"]
        local_stored_row = store.get_pdf_document(local_pdf_id)
        assert local_stored_row is not None
        assert local_stored_row["s3Bucket"] == cfg.presentations_dir.name or local_stored_row["s3Bucket"] == "diplomas-private"
        assert local_stored_row["s3Key"].startswith(f"ta-artifacts/{owner_a}/pdfs/{local_pdf_id}-")
        assert local_stored_row["filePath"] == ""
        assert not (cfg.presentations_dir / "pdfs" / f"{local_pdf_id}-konspekt.pdf").exists()

        # 2. Переключаем bridge на fake S3 драйвер (как vektor-media на Railway)
        fake_s3 = _FakeS3Storage(bucket="vektor-media")
        s3_bridge = ArtifactStorageBridge(fake_s3, cache_root=cfg.presentations_dir, bucket="vektor-media")
        app.state.ta_artifact_storage = s3_bridge
        tools.artifact_storage = s3_bridge
        sched.ta_artifact_storage = s3_bridge

        # 2a. PDF через export_pdf -> уходит в fake_s3
        s3_pdf_res = tools.export_pdf(
            owner_id=owner_a,
            title="Разбор задания 15 ЕГЭ",
            content_md="# Задание 15\n\nНеравенства и метод интервалов.",
            filename="razbor_15.pdf",
        )
        assert s3_pdf_res["ok"] is True
        s3_pdf_pub = s3_pdf_res["pdfDocument"]
        s3_pdf_id = s3_pdf_pub["id"]
        assert s3_pdf_pub["storageDriver"] == "s3"
        assert "s3Key" not in s3_pdf_pub and "s3Bucket" not in s3_pdf_pub and "filePath" not in s3_pdf_pub
        s3_pdf_row = store.get_pdf_document(s3_pdf_id)
        assert s3_pdf_row is not None and s3_pdf_row["s3Bucket"] == "vektor-media"
        assert (s3_pdf_row["s3Bucket"], s3_pdf_row["s3Key"]) in fake_s3.objects
        assert fake_s3.objects[(s3_pdf_row["s3Bucket"], s3_pdf_row["s3Key"])].startswith(b"%PDF")
        assert s3_pdf_row["filePath"] == ""

        # 2b. Создаём курс владельца A и экспортируем PPTX через API -> уходит в fake_s3
        c_resp = client_a.post(
            "/api/teacher-agent/courses",
            json={"title": "Алгебра ЕГЭ", "groups": ["ЕГЭ-1"]},
        )
        assert c_resp.status_code == 200, c_resp.text
        cid = c_resp.json()["course"]["id"]
        pptx_resp = client_a.post(
            f"/api/teacher-agent/courses/{cid}/export-pptx",
            json={
                "scopeType": "topic",
                "moduleTitle": "Уравнения",
                "topics": [{"id": "t1", "number": 1, "title": "Тригонометрия", "steps": [{"kind": "theory", "title": "Синус", "contentMd": "Формулы"}]}],
            },
        )
        assert pptx_resp.status_code == 200, pptx_resp.text
        pptx_pub = pptx_resp.json()["presentation"]
        assert pptx_pub["storageDriver"] == "s3"
        assert "filePath" not in pptx_pub and "s3Key" not in pptx_pub
        pres_id = pptx_pub["presentationId"]
        pres_row = store.get_presentation(pres_id)
        assert pres_row is not None and pres_row["ownerId"] == owner_a
        assert (pres_row["s3Bucket"], pres_row["s3Key"]) in fake_s3.objects

        # 2c. Legacy-файл (без s3_key, только на локальном диске) + загруженный course_files
        legacy_dir = cfg.presentations_dir / "files"
        legacy_dir.mkdir(parents=True, exist_ok=True)
        legacy_path = legacy_dir / "file-legacy01-notes.txt"
        legacy_path.write_text("Конспект на локальном диске", encoding="utf-8")
        store.save_generated_file(
            file_id="file-legacy01",
            owner_id=owner_a,
            title="Текстовый файл",
            filename="notes.txt",
            ext="txt",
            mime_type="text/plain; charset=utf-8",
            file_path=legacy_path,
            size_bytes=legacy_path.stat().st_size,
        )
        course_file = cfg.data_dir / "course_files" / "kept_material.txt"
        course_file.parent.mkdir(parents=True, exist_ok=True)
        course_file.write_text("Учебный материал курса", encoding="utf-8")

        # 3. GET /api/teacher-agent/artifacts: фильтрация по kind и q + отсутствие внутренних полей
        list_all = client_a.get("/api/teacher-agent/artifacts")
        assert list_all.status_code == 200, list_all.text
        payload_all = list_all.json()
        assert payload_all["retentionDays"] == 30
        assert payload_all["counts"]["all"] == 4
        assert payload_all["counts"]["pdf"] == 2
        assert payload_all["counts"]["presentation"] == 1
        assert payload_all["counts"]["file"] == 1
        for it in payload_all["artifacts"]:
            assert "filePath" not in it and "s3Bucket" not in it and "s3Key" not in it
            assert it["daysLeft"] is not None and 29 <= int(it["daysLeft"]) <= 30

        list_pdf_q = client_a.get("/api/teacher-agent/artifacts", params={"kind": "pdf", "q": "задания 15"})
        assert list_pdf_q.status_code == 200
        assert len(list_pdf_q.json()["artifacts"]) == 1
        assert list_pdf_q.json()["artifacts"][0]["id"] == s3_pdf_id

        # 4. Скачивание из fake S3 + заголовки безопасности + fallback для legacy
        dl_s3_pdf = client_a.get(f"/api/teacher-agent/pdfs/{s3_pdf_id}/download")
        assert dl_s3_pdf.status_code == 200
        assert dl_s3_pdf.content.startswith(b"%PDF")
        assert dl_s3_pdf.headers.get("x-content-type-options") == "nosniff"
        assert dl_s3_pdf.headers.get("content-security-policy") == "sandbox"

        dl_pptx = client_a.get(f"/api/teacher-agent/presentations/{pres_id}/download")
        assert dl_pptx.status_code == 200
        assert dl_pptx.content.startswith(b"PK")

        dl_legacy = client_a.get("/api/teacher-agent/files/file-legacy01/download")
        assert dl_legacy.status_code == 200
        assert "Конспект на локальном диске" in dl_legacy.text

        # 5. Предпросмотр PDF из S3: материализация в _s3_cache -> PNG-страница
        prev_man = client_a.get(f"/api/teacher-agent/pdfs/{s3_pdf_id}/preview")
        assert prev_man.status_code == 200, prev_man.text
        pages = prev_man.json()["pages"]
        assert len(pages) >= 1
        prev_page = client_a.get(pages[0]["url"])
        assert prev_page.status_code == 200
        assert prev_page.content.startswith(b"\x89PNG")
        assert any((cfg.presentations_dir / "_s3_cache").rglob("*.pdf"))

        # 6. Изоляция между пользователями: пользователь B получает 403 и не видит чужих файлов
        assert [x["id"] for x in client_b.get("/api/teacher-agent/artifacts").json()["artifacts"]] == []
        assert client_b.get(f"/api/teacher-agent/pdfs/{s3_pdf_id}/download").status_code == 403
        assert client_b.get(f"/api/teacher-agent/pdfs/{s3_pdf_id}/preview").status_code == 403
        assert client_b.get(f"/api/teacher-agent/presentations/{pres_id}/download").status_code == 403
        assert client_b.delete(f"/api/teacher-agent/artifacts/pdf/{s3_pdf_id}").status_code == 403

        # 7. Удаление артефакта пользователем A: удаляется запись из БД и объект из S3
        del_resp = client_a.delete(f"/api/teacher-agent/artifacts/pdf/{s3_pdf_id}")
        assert del_resp.status_code == 200
        assert (s3_pdf_row["s3Bucket"], s3_pdf_row["s3Key"]) not in fake_s3.objects
        assert client_a.get(f"/api/teacher-agent/pdfs/{s3_pdf_id}/download").status_code == 404

        # 8. Автоудаление через 30 дней в планировщике -> объект в S3 удаляется, /download и /preview отдают 410 Gone
        exp_pdf_bytes = build_document_pdf(
            title="Старый PDF",
            content_md="Срок хранения истёк",
            filename="old.pdf",
            include_base64=True,
        )
        old_bytes = __import__("base64").b64decode(exp_pdf_bytes["dataBase64"])
        old_key = build_artifact_object_key(owner_a, "pdf", "pdf-expired1", "old.pdf")
        client_a.portal.call(partial(fake_s3.put_object, "vektor-media", old_key, old_bytes, "application/pdf"))
        store.save_pdf_document(
            pdf_id="pdf-expired1",
            owner_id=owner_a,
            title="Старый PDF",
            filename="old.pdf",
            file_path="",
            page_count=1,
            size_bytes=len(old_bytes),
            s3_bucket="vektor-media",
            s3_key=old_key,
            storage_driver="s3",
            expires_at="2020-01-01T00:00:00Z",
        )

        # До прогона планировщика уже просрочен по дате -> 410 и скрыт из списка
        assert client_a.get("/api/teacher-agent/pdfs/pdf-expired1/download").status_code == 410
        assert all(x["id"] != "pdf-expired1" for x in client_a.get("/api/teacher-agent/artifacts").json()["artifacts"])

        pruned = client_a.portal.call(partial(sched.prune_expired_ta_artifacts, force=True))
        assert pruned >= 1
        assert ("vektor-media", old_key) not in fake_s3.objects
        exp_row = store.get_pdf_document("pdf-expired1")
        assert exp_row is not None and exp_row["expiredAt"] != "" and exp_row["s3Key"] == ""
        assert client_a.get("/api/teacher-agent/pdfs/pdf-expired1/download").status_code == 410
        assert client_a.get("/api/teacher-agent/pdfs/pdf-expired1/preview").status_code == 410
        # Материалы курсов не затрагиваются 30-дневным удалением артефактов
        assert course_file.is_file()


def test_course_export_pdf_s3_and_account_delete_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_app(tmp_path, monkeypatch)
    fake_s3 = _FakeS3Storage(bucket="vektor-media")

    with TestClient(app) as client:
        owner_id = _register(client, "art_del_user")
        cfg = app.state.teacher_agent_config
        bridge = ArtifactStorageBridge(fake_s3, cache_root=cfg.presentations_dir, bucket="vektor-media")
        app.state.ta_artifact_storage = bridge
        app.state.teacher_agent_tools.artifact_storage = bridge

        c_resp = client.post(
            "/api/teacher-agent/courses",
            json={"title": "Физика ЕГЭ", "groups": ["Ф-1"]},
        )
        assert c_resp.status_code == 200
        cid = c_resp.json()["course"]["id"]

        pdf_resp = client.post(
            f"/api/teacher-agent/courses/{cid}/export-pdf",
            json={
                "scopeType": "topic",
                "moduleTitle": "Механика",
                "topics": [{"id": "t-m1", "number": 1, "title": "Кинематика", "steps": [{"kind": "theory", "title": "Законы движения", "contentMd": "v = v0 + at"}]}],
            },
        )
        assert pdf_resp.status_code == 200, pdf_resp.text
        data = pdf_resp.json()
        assert data["ok"] is True
        assert "document" in data and "pdfDocument" in data
        pub_pdf = data["pdfDocument"]
        assert pub_pdf["storageDriver"] == "s3"
        assert "s3Key" not in pub_pdf and "filePath" not in pub_pdf

        artifacts = client.get("/api/teacher-agent/artifacts").json()["artifacts"]
        assert any(a["id"] == pub_pdf["id"] and a["kind"] == "pdf" for a in artifacts)
        assert len(fake_s3.objects) == 1

        dl = client.get(pub_pdf["downloadUrl"])
        assert dl.status_code == 200 and dl.content.startswith(b"%PDF")

        # Удаление аккаунта (152-ФЗ) очищает и S3-артефакт пользователя
        del_me = client.delete("/api/me")
        assert del_me.status_code == 200, del_me.text
        del_body = del_me.json()
        assert del_body["deleted"] is True
        assert del_body["teacherAgentDeleted"] is True
        assert del_body["teacherAgentRemovedFiles"] >= 1
        assert len(fake_s3.objects) == 0
