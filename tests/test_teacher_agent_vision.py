"""Тесты мультимодальной отправки изображений в чате и рабочей задаче ИИ-преподавателя."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from PIL import Image
import pytest

from backend.api.ta_common import normalize_attachment_images
from backend.config import Settings
from backend.main import create_app
from backend.teacher_agent.dsh_worker import session_paths


def _make_image_data_url(
    width: int = 120,
    height: int = 80,
    color: tuple[int, int, int] = (200, 30, 30),
    fmt: str = "PNG",
    *,
    exif_orientation: int | None = None,
) -> str:
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color)
    save_kw: dict[str, object] = {}
    if exif_orientation is not None and fmt.upper() == "JPEG":
        exif = img.getexif()
        exif[274] = exif_orientation
        save_kw["exif"] = exif.tobytes()
    img.save(buf, format=fmt, **save_kw)
    mime = "image/jpeg" if fmt.upper() == "JPEG" else f"image/{fmt.lower()}"
    return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def _make_vision_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TEACHER_AGENT_DB_PATH", raising=False)
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "test-onekey-secret")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-giga-secret")
    settings = Settings(db_path=tmp_path / "vision.db", env="development", dev_demo_mode=True)
    return create_app(settings)


def test_normalize_attachment_images_validation_exif_resize_and_thumb() -> None:
    # 1. Большое портретное фото (2400x1800) с EXIF orientation=6 (поворот на 90°) -> даунскейл <= 1600 и миниатюра
    large_exif_jpg = _make_image_data_url(2400, 1800, (10, 120, 220), fmt="JPEG", exif_orientation=6)
    norm = normalize_attachment_images([{"name": "../evil/IMG_001.jpg", "dataUrl": large_exif_jpg}])
    assert len(norm) == 1
    item = norm[0]
    assert item["name"] == "IMG_001.jpg"
    assert item["llmDataUrl"].startswith("data:image/jpeg;base64,")
    assert item["thumbDataUrl"].startswith("data:image/jpeg;base64,")
    assert len(item["thumbDataUrl"]) <= 32_000
    with Image.open(io.BytesIO(item["rawBytes"])) as out_img:
        assert max(out_img.size) <= 1600
        # EXIF orientation=6 меняет стороны 2400x1800 -> 1800x2400 (после ресайза 1200x1600)
        assert out_img.height > out_img.width

    # 2. SVG / URL / битый base64 / >4 изображений должны отклоняться с ValueError
    with pytest.raises(ValueError):
        normalize_attachment_images([{"name": "x.svg", "dataUrl": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="}])
    with pytest.raises(ValueError):
        normalize_attachment_images([{"name": "x.png", "dataUrl": "https://example.com/x.png"}])
    with pytest.raises(ValueError):
        normalize_attachment_images([{"name": "bad.png", "dataUrl": "data:image/png;base64,bm90LWFuLWltYWdl"}])
    small_png = _make_image_data_url(32, 32)
    with pytest.raises(ValueError):
        normalize_attachment_images([{"name": f"{i}.png", "dataUrl": small_png} for i in range(5)])


def test_chat_session_sends_multimodal_image_url_and_keeps_thumbnail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_vision_app(tmp_path, monkeypatch)
    seen_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            body = json.loads(request.content.decode("utf-8"))
            seen_payloads.append(body)
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "На изображении видна красная карточка с задачей.",
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 24, "total_tokens": 144},
                },
            )
        return httpx.Response(404, json={"error": "not mocked"})

    img_data_url = _make_image_data_url(90, 90, (210, 20, 20), fmt="PNG")
    with TestClient(app) as client:
        app.state.teacher_agent._http_transport = httpx.MockTransport(handler)
        app.state.teacher_agent._use_semantic_router = False

        res = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={
                "message": "Что в этом файле есть?",
                "model": "claude-opus-5-5",
                "modelLabel": "Claude Opus 5.5 · XHigh",
                "reasoningEffort": "xhigh",
                "attachmentImages": [{"name": "IMG20261130120241.png", "dataUrl": img_data_url}],
                "attachments": [{"name": "IMG20261130120241.png", "kind": "image"}],
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert "красная карточка" in data["reply"]
        assert data["toolsCalled"] == []

        # Проверяем, что в LLM ушёл именно multimodal image_url и без forced_tool
        assert len(seen_payloads) == 1
        sent = seen_payloads[0]
        assert sent["model"] == "claude-opus-5-5"
        assert sent.get("reasoning_effort") == "xhigh"
        assert sent.get("tool_choice") == "auto"
        user_msg = sent["messages"][-1]
        assert user_msg["role"] == "user"
        assert isinstance(user_msg["content"], list)
        assert user_msg["content"][0]["type"] == "text"
        assert "IMG20261130120241.png" in user_msg["content"][0]["text"]
        assert user_msg["content"][1]["type"] == "image_url"
        assert user_msg["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")

        # В истории чата должна сохраниться миниатюра для пузыря пользователя
        user_saved = data["messages"][0]
        assert user_saved["role"] == "user"
        saved_atts = (user_saved.get("meta") or {}).get("attachments") or []
        assert len(saved_atts) == 1
        assert saved_atts[0]["kind"] == "image"
        assert saved_atts[0]["dataUrl"].startswith("data:image/jpeg;base64,")

        # Проверка SSE streaming эндпоинта с изображением (включая ретрай без reasoning_effort при 400)
        stream_payloads: list[dict[str, object]] = []

        def stream_handler(request: httpx.Request) -> httpx.Response:
            body = json.loads(request.content.decode("utf-8"))
            stream_payloads.append(body)
            if "reasoning_effort" in body:
                return httpx.Response(400, json={"error": "unsupported reasoning_effort"})
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "Вижу синий квадрат."}}]},
            )

        app.state.teacher_agent._http_transport = httpx.MockTransport(stream_handler)
        blue_url = _make_image_data_url(80, 80, (20, 60, 220), fmt="PNG")
        s_resp = client.post(
            "/api/teacher-agent/chat-sessions/new/messages/stream",
            json={
                "message": "Опиши фото",
                "model": "claude-opus-5-5",
                "reasoningEffort": "xhigh",
                "attachmentImages": [{"name": "blue.png", "dataUrl": blue_url}],
            },
        )
        assert s_resp.status_code == 200
        assert "Вижу синий квадрат." in s_resp.text
        assert len(stream_payloads) == 2
        assert "reasoning_effort" not in stream_payloads[1]


def test_work_session_vision_stages_file_in_workspace_and_keeps_thumbnail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_vision_app(tmp_path, monkeypatch)
    seen_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            seen_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "Зелёный график успешно прочитан."}}]},
            )
        return httpx.Response(404)

    green_url = _make_image_data_url(100, 60, (20, 180, 40), fmt="PNG")
    with TestClient(app) as client:
        app.state.teacher_agent._http_transport = httpx.MockTransport(handler)
        app.state.teacher_agent._use_semantic_router = False

        res = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={
                "message": "Что изображено на графике?",
                "model": "gpt-6-astra",
                "modelLabel": "GPT-6 Astra · High",
                "attachmentImages": [{"name": "chart.png", "dataUrl": green_url}],
                "attachments": [{"name": "chart.png", "kind": "image"}],
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["ok"] is True
        assert "Зелёный график" in data["reply"]
        sid = data["session"]["id"]

        # Картинка должна быть выложена в workspace рабочей задачи и видна в workspaceFiles
        _, _, workspace, _ = session_paths(app.state.teacher_agent.dsh_worker.config.root_dir, "demo-teacher", sid)
        assert (workspace / "chart.png").is_file()
        assert "chart.png" in (data["session"].get("workspaceFiles") or [])

        # Локальный режим честно предупреждает о недоступности Vision
        loc = client.post(
            f"/api/teacher-agent/work-sessions/{sid}/messages",
            json={
                "message": "Проверь картинку локально",
                "forceLocal": True,
                "attachmentImages": [{"name": "chart.png", "dataUrl": green_url}],
            },
        )
        assert loc.status_code == 200
        assert "недоступен" in loc.json()["reply"].lower()
