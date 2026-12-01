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
from backend.teacher_agent.dsh_worker import DshSandboxWorker, DshWorkerConfig, session_paths
from tests.pg_test_utils import get_test_pg_url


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
    monkeypatch.delenv("TEACHER_AGENT_DATABASE_URL", raising=False)
    monkeypatch.setenv("TEACHER_AGENT_IGNORE_DOTENV", "1")
    monkeypatch.setenv("DSH_WORKER_ENABLED", "1")
    monkeypatch.setenv("ONEKEY_API_KEY", "test-onekey-secret")
    monkeypatch.setenv("CONTEST_GIGACHAT_API_KEY", "test-giga-secret")
    settings = Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / "vision"),
        env="development",
        dev_demo_mode=False,
    )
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
        assert client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={"message": "Что в этом файле есть?"},
        ).status_code == 401
        assert client.post(
            "/api/auth/register",
            json={"username": "vision_chat_u", "password": "secret123", "role": "tutor"},
        ).status_code == 200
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
        r_reg = client.post(
            "/api/auth/register",
            json={"username": "vision_work_u", "password": "secret123", "role": "tutor"},
        )
        assert r_reg.status_code == 200
        owner_id = f"user-{int(r_reg.json()['user']['id'])}"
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
        _, _, workspace, _ = session_paths(app.state.teacher_agent.dsh_worker.config.root_dir, owner_id, sid)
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


def test_chat_and_work_vision_route_through_warm_dsh_session_input_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _make_vision_app(tmp_path, monkeypatch)
    seen_calls: list[dict[str, object]] = []

    def fake_dsh_runner(**kwargs):
        seen_calls.append(kwargs)
        inp = kwargs.get("input_blocks")
        ws: Path = kwargs["workspace"]
        ws_names = sorted(p.name for p in ws.iterdir() if p.is_file())
        return {
            "ok": True,
            "finishReason": "completed",
            "finalResponse": (
                f"DSH Vision OK (has_blocks={isinstance(inp, list)}, "
                f"resume={kwargs.get('resume')}, files={ws_names})"
            ),
            "eventsCount": 3,
            "durationMs": 40,
            "usage": {"inputTokens": 50, "outputTokens": 20, "totalTokens": 70},
            "error": "",
        }

    png_url = _make_image_data_url(80, 60, (180, 40, 90), fmt="PNG")
    with TestClient(app) as client:
        assert client.post(
            "/api/auth/register",
            json={"username": "vision_dsh_u", "password": "secret123", "role": "tutor"},
        ).status_code == 200
        worker = DshSandboxWorker(
            DshWorkerConfig(
                enabled=True,
                root_dir=tmp_path / "dsh_vision",
                profile="sdk",
                provider="vektor-openai",
                model="deepseek-flash",
                base_url="http://127.0.0.1:9/v1",
                api_key="test-dsh-key",
            ),
            runner_fn=fake_dsh_runner,
        )
        app.state.dsh_worker = worker
        app.state.teacher_agent.dsh_worker = worker
        app.state.teacher_agent._use_semantic_router = False

        # 1. В режиме «Чат» картинка уходит в Session.run(input=[text, image]) внутри единого dsh_harness
        chat_r1 = client.post(
            "/api/teacher-agent/chat-sessions/new/messages",
            json={
                "message": "Разбери схему JOIN на фото.",
                "model": "deepseek-flash",
                "attachmentImages": [{"name": "schema.png", "dataUrl": png_url}],
                "attachments": [{"name": "schema.png", "kind": "image"}],
            },
        )
        assert chat_r1.status_code == 200
        d1 = chat_r1.json()
        assert d1["ok"] is True
        assert d1["mode"] == "dsh_harness"
        assert "has_blocks=True" in d1["reply"]
        chat_sid = d1["session"]["id"]

        c1_call = seen_calls[-1]
        blocks1 = c1_call["input_blocks"]
        assert isinstance(blocks1, list) and len(blocks1) == 2
        assert blocks1[0]["type"] == "text"
        assert "schema.png" in blocks1[0]["text"]
        assert blocks1[1]["type"] == "image"
        assert blocks1[1]["mimeType"] == "image/png"
        assert not str(blocks1[1]["data"]).startswith("data:")
        assert (d1["messages"][0].get("meta") or {}).get("attachments")[0]["dataUrl"].startswith("data:image/jpeg;base64,")

        # 2. Следующий текстовый ход в том же чате продолжает ПРОГРЕТУЮ dsh-сессию (resume=True)
        chat_r2 = client.post(
            f"/api/teacher-agent/chat-sessions/{chat_sid}/messages",
            json={"message": "А теперь приведи SQL-пример по этой схеме.", "model": "deepseek-flash"},
        )
        assert chat_r2.status_code == 200
        d2 = chat_r2.json()
        assert d2["mode"] == "dsh_harness"
        assert "resume=True" in d2["reply"]
        assert seen_calls[-1]["input_blocks"] is None
        assert seen_calls[-1]["resume"] is True

        # 3. В «Работе» как обычная модель, так и deepseek-harness принимают фото через input_blocks и кладут его в ./
        work_r1 = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={
                "message": "Создай задание по этому фото.",
                "model": "deepseek-flash",
                "attachmentImages": [{"name": "board.png", "dataUrl": png_url}],
            },
        )
        assert work_r1.status_code == 200
        wd1 = work_r1.json()
        assert wd1["mode"] == "dsh_harness"
        assert "has_blocks=True" in wd1["reply"]
        assert "board.png" in (wd1["session"].get("workspaceFiles") or [])

        work_r2 = client.post(
            "/api/teacher-agent/work-sessions/new/messages",
            json={
                "message": "Обработай фото в песочнице.",
                "model": "deepseek-harness",
                "attachmentImages": [{"name": "lab_photo.png", "dataUrl": png_url}],
            },
        )
        assert work_r2.status_code == 200
        wd2 = work_r2.json()
        assert wd2["mode"] == "dsh_worker"
        assert "has_blocks=True" in wd2["reply"]
        assert "lab_photo.png" in (wd2["session"].get("workspaceFiles") or [])

