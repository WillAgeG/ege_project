"""Тесты извлечения текста из PDF/DOCX/XLSX/PPTX на Rust `kreuzberg`, API `/attachments/extract` и маршрутизации общих документов."""

from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from typing import Any

from docx import Document
from fastapi.testclient import TestClient
import httpx
from openpyxl import Workbook
from pptx import Presentation
import pytest
import typst

from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.config import ModelEndpointSpec, TeacherAgentConfig
from backend.teacher_agent.decision_router import (
    GeminiDecisionRouter,
    decision_from_semantic_route,
)
from backend.teacher_agent.doc_extract import (
    MAX_DOCUMENT_UPLOAD_BYTES,
    extract_document_bytes,
    is_binary_document_filename,
    is_homework_review_attachment,
)
from backend.teacher_agent.orchestrator import TeacherAgentOrchestrator
from backend.teacher_agent.orchestrator_helpers import _needs_auto_grounding
from backend.teacher_agent.seed import DEMO_OWNER_ID, seed_demo_stand
from backend.teacher_agent.semantic_router import RouteDecision
from backend.teacher_agent.store import TeacherAgentStore
from backend.teacher_agent.tools import TeacherAgentTools
from tests.pg_test_utils import get_test_pg_url, track_closeable


def _make_pdf_bytes(text: str) -> bytes:
    src = f'#set page(width: 210mm, height: 297mm)\n{text}\n'.encode("utf-8")
    return bytes(typst.compile(src))


def _make_docx_bytes() -> bytes:
    doc = Document()
    doc.add_heading("Квартальный отчёт Вектор", level=1)
    doc.add_paragraph("Итоговая выручка выросла на 42% за счёт нового курса.")
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Предмет"
    tbl.cell(0, 1).text = "Учеников"
    tbl.cell(1, 0).text = "Математика"
    tbl.cell(1, 1).text = "128"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _make_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Смета"
    ws.append(["Статья", "Сумма"])
    ws.append(["Хостинг Railway", 4500])
    ws.append(["Tavily API", 1200])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_pptx_bytes() -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Архитектура ИИ-помощника"
    slide.placeholders[1].text = "Ключевые модули: Rust kreuzberg и Gemini Decision 1."
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_cfg(tmp_path: Path, **overrides: object) -> TeacherAgentConfig:
    dsn = get_test_pg_url(tmp_path / "ta_doc")
    base_kw: dict[str, object] = {
        "api_key": "rk_test",
        "base_url": "https://contest.ctai.dev/v1",
        "model": "ai-sage/GigaChat3-10B-A1.8B",
        "timeout_sec": 15.0,
        "stand_now_iso": "2026-12-03T12:00:00+09:00",
        "tz_name": "Asia/Yakutsk",
        "database_url": dsn,
        "data_dir": tmp_path,
        "presentations_dir": tmp_path / "pres",
        "gemini_api_key": "gem_test_key",
        "gemini_decision_model": "gemini-decision-1",
        "gemini_decision_enabled": True,
    }
    base_kw.update(overrides)
    return TeacherAgentConfig(**base_kw)  # type: ignore[arg-type]


def test_extract_pdf_docx_xlsx_pptx_and_plain_text() -> None:
    pdf_bytes = _make_pdf_bytes("= План подготовки\nРаздел 1: тригонометрия и производные.")
    res_pdf = extract_document_bytes(pdf_bytes, "plan.pdf")
    assert res_pdf["ok"] is True, res_pdf
    assert res_pdf["ext"] == ".pdf"
    assert res_pdf["engine"] == "kreuzberg"
    assert "тригонометрия" in res_pdf["text"].lower()
    assert res_pdf["pageCount"] == 1
    assert "PDF" in res_pdf["summary"]

    res_docx = extract_document_bytes(_make_docx_bytes(), "report.docx")
    assert res_docx["ok"] is True, res_docx
    assert res_docx["ext"] == ".docx"
    assert "42%" in res_docx["text"]
    assert "Математика" in res_docx["text"]
    assert "128" in res_docx["text"]

    res_xlsx = extract_document_bytes(_make_xlsx_bytes(), "budget.xlsx")
    assert res_xlsx["ok"] is True, res_xlsx
    assert res_xlsx["ext"] == ".xlsx"
    assert "Railway" in res_xlsx["text"]
    assert "4500" in res_xlsx["text"]
    assert "XLSX" in res_xlsx["summary"]

    res_pptx = extract_document_bytes(_make_pptx_bytes(), "deck.pptx")
    assert res_pptx["ok"] is True, res_pptx
    assert res_pptx["ext"] == ".pptx"
    assert "kreuzberg" in res_pptx["text"]
    assert "PPTX" in res_pptx["summary"]

    # Plain UTF-8 and CP1251
    res_utf = extract_document_bytes("Привет, мир!\nСтрока 2".encode("utf-8"), "notes.txt")
    assert res_utf["ok"] is True
    assert "Привет, мир!" in res_utf["text"]

    res_cp = extract_document_bytes("Таблица учеников 2026".encode("cp1251"), "table.csv")
    assert res_cp["ok"] is True
    assert "Таблица учеников 2026" in res_cp["text"]


def test_extract_validation_blocked_oversize_and_blank_scan_pdf() -> None:
    assert is_binary_document_filename("contract.pdf") is True
    assert is_binary_document_filename("report.docx") is True
    assert is_binary_document_filename("submission.sql") is False

    res_exe = extract_document_bytes(b"MZ\x90\x00", "setup.exe")
    assert res_exe["ok"] is False
    assert "не поддерживается" in res_exe["error"].lower()

    res_zip = extract_document_bytes(b"PK\x03\x04", "archive.zip")
    assert res_zip["ok"] is False

    res_empty = extract_document_bytes(b"", "empty.pdf")
    assert res_empty["ok"] is False

    res_big = extract_document_bytes(b"a" * (MAX_DOCUMENT_UPLOAD_BYTES + 1), "huge.pdf")
    assert res_big["ok"] is False
    assert "20 мб" in res_big["error"].lower()

    # Пустой PDF без текстового слоя (аналог скана)
    blank_pdf = _make_pdf_bytes("")
    res_blank = extract_document_bytes(blank_pdf, "scan.pdf")
    assert res_blank["ok"] is False
    assert "скан" in res_blank["error"].lower() or "текстов" in res_blank["error"].lower()


def test_homework_review_vs_general_doc_heuristic() -> None:
    assert is_homework_review_attachment("Сделай краткую выжимку из документа", "Договор аренды...", "contract.pdf") is False
    assert is_homework_review_attachment("Посчитай итого по таблице", "| Статья | Сумма |\n| --- | --- |", "budget.xlsx") is False
    assert is_homework_review_attachment("О чём этот документ?", "Тема урока: геометрия.", "lecture.docx") is False
    assert is_homework_review_attachment("Проверь работу студента по критериям", "Ответ студента...", "hw.docx") is True
    assert is_homework_review_attachment("Посмотри решение", "SELECT * FROM students INNER JOIN groups ON ...", "submission.sql") is True
    assert is_homework_review_attachment("Проверь домашнюю работу", "SELECT 1;", "lab2.sql") is True


def test_decision_router_and_orchestrator_general_pdf_chat_qa(tmp_path: Path) -> None:
    # 1. Офлайн fallback decision_from_semantic_route не включает review_submission на общий PDF
    route_rev = RouteDecision("review_submission", "review_submission", None, 0.72, 0.2, 0.72, "medium", "lexical_fallback", {})
    dec_pdf = decision_from_semantic_route(
        route_rev,
        message="Сделай выжимку по ключевым пунктам документа",
        has_files=True,
        agent_mode="chat",
        attachment_filename="report.pdf",
        attachment_text="Глава 1. Итоги квартала. Выручка выросла на 30%.",
    )
    assert dec_pdf.is_chat_only() is True
    assert dec_pdf.primary_intent == "general_chat"
    assert dec_pdf.allowed_tool_names == ()
    assert (
        _needs_auto_grounding(
            "Какая главная тема этого документа?",
            "Глава 1. Итоги квартала.",
            {"toolsCalled": []},
            agent_mode="chat",
            route=dec_pdf.to_route_decision(),
            attachment_filename="report.pdf",
        )
        is False
    )

    # 2. А студенческая SQL-работа по-прежнему триггерит review_submission!
    dec_sql = decision_from_semantic_route(
        route_rev,
        message="Проверь работу студента",
        has_files=True,
        agent_mode="work",
        attachment_filename="submission.sql",
        attachment_text="SELECT s.name FROM students s INNER JOIN groups g ON g.id = s.group_id;",
    )
    assert dec_sql.is_chat_only() is False
    assert "review_submission" in dec_sql.allowed_tool_names

    # 3. Полный проход через TeacherAgentOrchestrator с 50 000-символьным PDF:
    # весь текст (>>4000 и >>36000 символов при context_window=200k) доходит до LLM, инструменты не навязываются
    spec = ModelEndpointSpec(
        id="test-200k",
        name="Test 200K",
        sub="High",
        badge="200K",
        provider="newapi",
        api_model="test-200k",
        base_url="https://contest.ctai.dev/v1",
        api_key="rk_test",
        context_window=200_000,
    )
    cfg = _make_cfg(tmp_path, model_specs=(spec,), default_model_id="test-200k")
    store = track_closeable(TeacherAgentStore(cfg.database_url))
    seed_demo_stand(store, reset=True, presentations_dir=cfg.presentations_dir, owner_id=DEMO_OWNER_ID)
    tools = TeacherAgentTools(store, cfg)

    captured_llm_payloads: list[dict[str, Any]] = []
    long_pdf_text = ("Абзац аналитического отчёта о продажах и метриках. " * 1000) + "СЕКРЕТНЫЙ_ИТОГ_9941"
    assert len(long_pdf_text) > 50_000

    def decision_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        assert "report.pdf" in body["input"]
        return httpx.Response(
            200,
            json={
                "answers": {
                    "execution_mode": {"choice": "chat_only", "confidence": 0.95},
                    "primary_intent": {"choice": "general_chat", "confidence": 0.95},
                    "needs_review_tool": {"noul": 0.03},
                    "prompt_injection_risk": {"noul": 0.02},
                }
            },
        )

    def llm_handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        captured_llm_payloads.append(body)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Главный итог из документа: код СЕКРЕТНЫЙ_ИТОГ_9941.",
                        }
                    }
                ],
                "usage": {"prompt_tokens": 300, "completion_tokens": 25, "total_tokens": 325},
            },
        )

    orch = TeacherAgentOrchestrator(
        tools,
        cfg,
        http_transport=httpx.MockTransport(llm_handler),
        decision_http_transport=httpx.MockTransport(decision_handler),
    )

    res = asyncio.run(
        orch.handle_message(
            message="Найди итоговый код в конце этого PDF",
            owner_id=DEMO_OWNER_ID,
            attachment_text=long_pdf_text,
            attachment_filename="report.pdf",
            agent_mode="chat",
            model_id="test-200k",
        )
    )
    assert res["ok"] is True
    assert "СЕКРЕТНЫЙ_ИТОГ_9941" in res["reply"]
    assert res.get("reviewCard") is None
    assert len(captured_llm_payloads) == 1
    sent_user_msg = captured_llm_payloads[0]["messages"][-1]["content"]
    assert "СЕКРЕТНЫЙ_ИТОГ_9941" in sent_user_msg, "full 50k-char PDF must reach LLM under 200k context budget"
    assert "tools" not in captured_llm_payloads[0], "general PDF Q&A should run in pure chat_only without forcing tools"


def test_http_attachments_extract_and_chat_upload_binary_docs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CONTEST_GIGACHAT_API_KEY", raising=False)
    monkeypatch.delenv("GIGACHAT_API_KEY", raising=False)
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "app"),
        env="development",
        dev_demo_mode=False,
    )
    app = create_app(settings)
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={"username": "doc_tester", "password": "secret123", "displayName": "Тестер", "role": "tutor"},
        )
        assert reg.status_code == 200, reg.text

        # 1. POST /api/teacher-agent/attachments/extract с реальным DOCX
        docx_bytes = _make_docx_bytes()
        r_docx = client.post(
            "/api/teacher-agent/attachments/extract",
            files={"file": ("quarterly.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert r_docx.status_code == 200, r_docx.text
        data_docx = r_docx.json()
        assert data_docx["ok"] is True
        assert data_docx["ext"] == ".docx"
        assert "42%" in data_docx["text"]
        assert "Математика" in data_docx["text"]

        # 2. POST /api/teacher-agent/attachments/extract с реальным PDF
        pdf_bytes = _make_pdf_bytes("= Договор\nСумма контракта составляет 750 000 рублей.")
        r_pdf = client.post(
            "/api/teacher-agent/attachments/extract",
            files={"file": ("contract.pdf", pdf_bytes, "application/pdf")},
        )
        assert r_pdf.status_code == 200, r_pdf.text
        data_pdf = r_pdf.json()
        assert data_pdf["ok"] is True
        assert data_pdf["ext"] == ".pdf"
        assert "750 000" in data_pdf["text"]

        # 3. Заблокированный .exe -> 422
        r_bad = client.post(
            "/api/teacher-agent/attachments/extract",
            files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        )
        assert r_bad.status_code == 422

        # 4. POST /api/teacher-agent/chat/upload с реальным DOCX извлекает текст через kreuzberg без бинарного мусора
        r_up = client.post(
            "/api/teacher-agent/chat/upload",
            data={"message": "Сделай краткую выжимку из документа", "mode": "chat"},
            files={"file": ("quarterly.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert r_up.status_code == 200, r_up.text
        up_data = r_up.json()
        assert up_data.get("ok") is True
        assert "\x00" not in str(up_data.get("reply") or "")
