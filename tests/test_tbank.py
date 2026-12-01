"""Тесты Т-Банка (Т-Касса API v2): подпись SHA-256, СБП QR, карты РФ, webhook OK, возвраты, подписки и Sandbox."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import httpx

from backend.config import PaymentsConfig, Settings, load_payments_config
from backend.main import create_app
from tests.pg_test_utils import get_test_pg_url
from backend.tbank import (
    compute_tbank_token,
    is_tbank_webhook_ip,
    normalize_tbank_status,
    verify_tbank_token,
)


def _tbank_settings(
    tmp_path: Path,
    name: str = "tbank.db",
    *,
    terminal_key: str | None = "1700000000001DEMO",
    password: str | None = "tb_secret_pass_123",
    sandbox: bool = True,
    local_mock: bool = False,
    receipt_enabled: bool = False,
    admin_token: str = "tb-admin-secret",
    env: str = "development",
) -> Settings:
    return Settings(
        env=env,
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / name),
        dev_demo_mode=False,
        admin_api_token=admin_token,
        public_base_url="https://vektor-ege.example.com",
        payments=PaymentsConfig(
            provider="tbank",
            tbank_terminal_key=terminal_key,
            tbank_password=password,
            tbank_api_url="https://securepay.tinkoff.ru/v2",
            tbank_sandbox=sandbox,
            tbank_local_mock=local_mock,
            tbank_sbp_qr_enabled=True,
            tbank_receipt_enabled=receipt_enabled,
            tbank_check_webhook_ip=False,
        ),
    )


def test_tbank_token_status_ip_and_config(monkeypatch) -> None:
    payload = {
        "TerminalKey": "TBankTest",
        "Amount": 100000,
        "OrderId": "pi-123",
        "Success": True,
        "Status": "CONFIRMED",
        "DATA": {"QR": "true"},
        "Receipt": {"Taxation": "usn_income"},
    }
    tok = compute_tbank_token(payload, "secret_pwd")
    # bool True должен сериализоваться как "true", а вложенные dict игнорироваться
    expected_concat = "100000" + "pi-123" + "secret_pwd" + "CONFIRMED" + "true" + "TBankTest"
    import hashlib

    assert tok == hashlib.sha256(expected_concat.encode("utf-8")).hexdigest()
    signed = {**payload, "Token": tok}
    assert verify_tbank_token(signed, "secret_pwd") is True
    assert verify_tbank_token({**payload, "Token": tok.upper()}, "secret_pwd") is True
    assert verify_tbank_token({**payload, "Amount": 99900, "Token": tok}, "secret_pwd") is False
    assert verify_tbank_token(payload, "secret_pwd") is False

    assert normalize_tbank_status("CONFIRMED") == "succeeded"
    assert normalize_tbank_status("AUTHORIZED") == "waiting_for_capture"
    assert normalize_tbank_status("REJECTED") == "canceled"
    assert normalize_tbank_status("DEADLINE_EXPIRED") == "canceled"
    assert normalize_tbank_status("REFUNDED") == "refunded"
    assert normalize_tbank_status("NEW") == "pending"

    assert is_tbank_webhook_ip("91.194.226.15") is True
    assert is_tbank_webhook_ip("91.218.132.10") is True
    assert is_tbank_webhook_ip("212.233.80.20") is True
    assert is_tbank_webhook_ip("1.2.3.4") is False

    monkeypatch.setenv("PAYMENTS_PROVIDER", "auto")
    monkeypatch.setenv("TBANK_TERMINAL_KEY", "TermKeyDEMO")
    monkeypatch.setenv("TBANK_PASSWORD", "Pass123")
    monkeypatch.setenv("TBANK_SANDBOX", "1")
    monkeypatch.setenv("TBANK_LOCAL_MOCK", "1")
    monkeypatch.setenv("VEKTOR_ENV", "production")
    monkeypatch.delenv("TBANK_API_URL", raising=False)
    cfg_prod = load_payments_config()
    assert cfg_prod.active_provider == "tbank"
    assert cfg_prod.tbank_configured is True
    assert cfg_prod.tbank_local_mock is False  # принудительно отключён в production
    assert cfg_prod.tbank_api_url == "https://securepay.tinkoff.ru/v2"

    monkeypatch.setenv("VEKTOR_ENV", "development")
    monkeypatch.setenv("TBANK_TERMINAL_KEY", "LiveTerm123")
    cfg_sbx = load_payments_config()
    assert cfg_sbx.tbank_local_mock is True
    assert cfg_sbx.tbank_api_url == "https://rest-api-test.tinkoff.ru/v2"


def test_tbank_sbp_qr_webhook_idempotency_card_sync_refund_and_subscription(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    term_key = "1700000000001DEMO"
    password = "tb_secret_password"
    admin_tok = "tb-admin-tok"
    app = create_app(
        _tbank_settings(
            tmp_path,
            "tbank_flow.db",
            terminal_key=term_key,
            password=password,
            sandbox=True,
            local_mock=False,
            admin_token=admin_tok,
        )
    )

    remote_payments: dict[str, dict[str, Any]] = {}
    recorded_calls: list[tuple[str, dict[str, Any]]] = []

    def tbank_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content.decode("utf-8"))
        assert body["TerminalKey"] == term_key
        assert verify_tbank_token(body, password) is True
        recorded_calls.append((path, body))

        if path == "/v2/Init":
            pid = str(5000 + len(remote_payments) + 1)
            remote_payments[pid] = {
                "PaymentId": pid,
                "OrderId": body["OrderId"],
                "Amount": body["Amount"],
                "Status": "NEW",
            }
            return httpx.Response(
                200,
                json={
                    "Success": True,
                    "ErrorCode": "0",
                    "TerminalKey": term_key,
                    "Status": "NEW",
                    "PaymentId": pid,
                    "OrderId": body["OrderId"],
                    "Amount": body["Amount"],
                    "PaymentURL": f"https://pay.tbank.ru/new/{pid}",
                },
            )
        if path == "/v2/GetQr":
            pid = str(body["PaymentId"])
            order_id = remote_payments[pid]["OrderId"]
            dt = body.get("DataType", "PAYLOAD")
            data_val = (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10"/></svg>'
                if dt == "IMAGE"
                else f"https://qr.nspk.ru/AD1000{pid}_{order_id}"
            )
            return httpx.Response(
                200,
                json={
                    "Success": True,
                    "ErrorCode": "0",
                    "TerminalKey": term_key,
                    "OrderId": order_id,
                    "PaymentId": pid,
                    "Data": data_val,
                },
            )
        if path == "/v2/GetState":
            pid = str(body["PaymentId"])
            st = remote_payments[pid]
            return httpx.Response(
                200,
                json={
                    "Success": True,
                    "ErrorCode": "0",
                    "TerminalKey": term_key,
                    "OrderId": st["OrderId"],
                    "PaymentId": pid,
                    "Status": st["Status"],
                    "Amount": st["Amount"],
                },
            )
        if path == "/v2/Cancel":
            pid = str(body["PaymentId"])
            remote_payments[pid]["Status"] = "REFUNDED"
            return httpx.Response(
                200,
                json={
                    "Success": True,
                    "ErrorCode": "0",
                    "TerminalKey": term_key,
                    "OrderId": remote_payments[pid]["OrderId"],
                    "PaymentId": pid,
                    "Status": "REFUNDED",
                    "OriginalAmount": remote_payments[pid]["Amount"],
                    "NewAmount": max(0, int(remote_payments[pid]["Amount"]) - int(body.get("Amount") or 0)),
                },
            )
        return httpx.Response(404)

    with TestClient(app) as client:
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(tbank_handler))

        assert (
            client.post(
                "/api/auth/register",
                json={"username": "tb_stu", "password": "secret123", "displayName": "Артём С."},
            ).status_code
            == 200
        )

        # 1. /api/me и /api/admin/ops отражают tbank
        me = client.get("/api/me").json()
        assert me["payments"]["provider"] == "tbank"
        assert me["payments"]["enabled"] is True
        assert me["payments"]["tbankEnabled"] is True
        assert me["payments"]["tbankSandbox"] is True

        ops = client.get("/api/admin/ops", headers={"X-Admin-Token": admin_tok})
        assert ops.status_code == 200
        assert ops.json()["payments"]["provider"] == "tbank"
        assert ops.json()["payments"]["tbankConfigured"] is True

        # 2. Пополнение по СБП -> mode="qr" + sbpPayload + data:image/svg+xml;base64,...
        r_sbp = client.post("/api/payments/topup", json={"amount": 1000, "method": "sbp", "returnPath": "/#market"})
        assert r_sbp.status_code == 200, r_sbp.text
        sbp_body = r_sbp.json()
        assert sbp_body["mode"] == "qr"
        assert sbp_body["provider"] == "tbank"
        assert sbp_body["sbpPayload"].startswith("https://qr.nspk.ru/")
        assert sbp_body["sbpQrDataUri"].startswith("data:image/svg+xml;base64,")
        intent1 = sbp_body["intent"]
        assert intent1["totalRub"] == 1000
        pid1 = intent1["providerPaymentId"]

        # 3. Webhook с неверной подписью -> 403
        bad_wh = {
            "TerminalKey": term_key,
            "OrderId": intent1["id"],
            "Success": True,
            "Status": "CONFIRMED",
            "PaymentId": int(pid1),
            "Amount": 100000,
            "Token": "0" * 64,
        }
        assert client.post("/api/payments/tbank/webhook", json=bad_wh).status_code == 403

        # 4. Валидный webhook возвращает ровно "OK" (text/plain) и зачисляет баланс 1 раз
        good_wh = {
            "TerminalKey": term_key,
            "OrderId": intent1["id"],
            "Success": True,
            "Status": "CONFIRMED",
            "PaymentId": int(pid1),
            "Amount": 100000,
        }
        good_wh["Token"] = compute_tbank_token(good_wh, password)
        r_wh1 = client.post("/api/payments/tbank/webhook", json=good_wh)
        assert r_wh1.status_code == 200
        assert r_wh1.text == "OK"
        assert r_wh1.headers["content-type"].startswith("text/plain")

        # Дубликат webhook не начисляет повторно
        r_wh2 = client.post("/api/payments/tbank/webhook", json=good_wh)
        assert r_wh2.status_code == 200
        assert r_wh2.text == "OK"
        chk1 = client.get(f"/api/payments/intents/{intent1['id']}").json()
        assert chk1["wallet"]["balanceRub"] == 1000

        # 5. Заниженная сумма в webhook помечает intent как canceled без зачисления
        r_under_top = client.post("/api/payments/topup", json={"amount": 500, "method": "sbp"})
        assert r_under_top.status_code == 200
        intent_under = r_under_top.json()["intent"]
        under_wh = {
            "TerminalKey": term_key,
            "OrderId": intent_under["id"],
            "Success": True,
            "Status": "CONFIRMED",
            "PaymentId": int(intent_under["providerPaymentId"]),
            "Amount": 10000,
        }
        under_wh["Token"] = compute_tbank_token(under_wh, password)
        assert client.post("/api/payments/tbank/webhook", json=under_wh).text == "OK"
        chk_under = client.get(f"/api/payments/intents/{intent_under['id']}").json()
        assert chk_under["intent"]["status"] == "canceled"
        assert chk_under["wallet"]["balanceRub"] == 1000

        # 6. Пополнение картой -> mode="redirect", сверка через GetState (/intents/{id} и /admin/.../sync)
        r_card = client.post("/api/payments/topup", json={"amount": 500, "method": "card"})
        assert r_card.status_code == 200
        card_body = r_card.json()
        assert card_body["mode"] == "redirect"
        assert card_body["confirmationUrl"].startswith("https://pay.tbank.ru/new/")
        intent2 = card_body["intent"]
        assert intent2["totalRub"] == 515  # +3% карты РФ
        pid2 = intent2["providerPaymentId"]
        remote_payments[pid2]["Status"] = "CONFIRMED"

        r_sync = client.post(f"/api/admin/payments/{intent2['id']}/sync", headers={"X-Admin-Token": admin_tok})
        assert r_sync.status_code == 200
        assert r_sync.json()["creditedNow"] is True
        assert r_sync.json()["wallet"]["balanceRub"] == 1500

        # 7. Возврат по T-Bank платежу -> POST /v2/Cancel
        r_ref_list = client.get("/api/payments/refunds").json()
        assert r_ref_list["refundableRub"] == 1500

        r_ref_req = client.post(
            "/api/payments/refunds",
            json={"amount": 300, "paymentIntentId": intent1["id"], "reason": "Тест возврата"},
        )
        assert r_ref_req.status_code == 200, r_ref_req.text
        ref_id = r_ref_req.json()["refund"]["id"]

        r_disp = client.post(
            f"/api/admin/refunds/{ref_id}/dispatch",
            json={"reviewNote": "Одобрено"},
            headers={"X-Admin-Token": admin_tok},
        )
        assert r_disp.status_code == 200, r_disp.text
        assert r_disp.json()["mode"] == "tbank"
        assert r_disp.json()["refund"]["status"] == "succeeded"
        cancel_calls = [c for p, c in recorded_calls if p == "/v2/Cancel"]
        assert len(cancel_calls) == 1
        assert cancel_calls[0]["Amount"] == 30000
        assert str(cancel_calls[0]["PaymentId"]) == pid1

        # 8. Подписка ИИ: активация по webhook (OrderId=sub-...)
        r_sub1 = client.post(
            "/api/teacher-agent/subscription/checkout",
            json={"planId": "start", "method": "sbp"},
        )
        assert r_sub1.status_code == 200, r_sub1.text
        sub1 = r_sub1.json()
        assert sub1["provider"] == "tbank"
        assert sub1["orderId"].startswith("sub-")
        assert sub1["sbpPayload"].startswith("https://qr.nspk.ru/")

        sub_wh = {
            "TerminalKey": term_key,
            "OrderId": sub1["orderId"],
            "Success": True,
            "Status": "CONFIRMED",
            "PaymentId": int(sub1["paymentId"]),
            "Amount": 49000,
        }
        sub_wh["Token"] = compute_tbank_token(sub_wh, password)
        r_sub_wh = client.post("/api/payments/tbank/webhook", json=sub_wh)
        assert r_sub_wh.status_code == 200
        assert r_sub_wh.text == "OK"
        ta_st = client.get("/api/teacher-agent/state").json()
        assert ta_st["subscription"]["planId"] == "start"

        # 9. Повторная оплата активной подписки start через Т-Кассу продлевает срок на +30 дней (всего ~60)
        from datetime import datetime, timedelta, timezone

        first_exp_iso = ta_st["subscription"]["expiresAt"]
        assert first_exp_iso is not None
        first_exp_dt = datetime.fromisoformat(first_exp_iso)

        r_sub_renew = client.post(
            "/api/teacher-agent/subscription/checkout",
            json={"planId": "start", "method": "sbp"},
        )
        assert r_sub_renew.status_code == 200
        sub_renew = r_sub_renew.json()
        renew_wh = {
            "TerminalKey": term_key,
            "OrderId": sub_renew["orderId"],
            "Success": True,
            "Status": "CONFIRMED",
            "PaymentId": int(sub_renew["paymentId"]),
            "Amount": 49000,
        }
        renew_wh["Token"] = compute_tbank_token(renew_wh, password)
        assert client.post("/api/payments/tbank/webhook", json=renew_wh).text == "OK"
        # Повторный webhook того же заказа идемпотентен и не добавляет лишних 30 дней
        assert client.post("/api/payments/tbank/webhook", json=renew_wh).text == "OK"

        ta_st_renewed = client.get("/api/teacher-agent/state").json()
        assert ta_st_renewed["subscription"]["planId"] == "start"
        renew_exp_dt = datetime.fromisoformat(ta_st_renewed["subscription"]["expiresAt"])
        assert timedelta(days=29, hours=23) < (renew_exp_dt - first_exp_dt) < timedelta(days=30, minutes=5)
        assert timedelta(days=59) < (renew_exp_dt - datetime.now(timezone.utc)) < timedelta(days=61)

        # 10. Подписка ИИ: переход на Pro через GET /api/teacher-agent/subscription/orders/{order_id} (GetState)
        r_sub2 = client.post(
            "/api/teacher-agent/subscription/checkout",
            json={"planId": "pro", "method": "card"},
        )
        assert r_sub2.status_code == 200
        sub2 = r_sub2.json()
        remote_payments[sub2["paymentId"]]["Status"] = "CONFIRMED"

        r_ord = client.get(f"/api/teacher-agent/subscription/orders/{sub2['orderId']}")
        assert r_ord.status_code == 200, r_ord.text
        assert r_ord.json()["order"]["status"] == "succeeded"
        assert r_ord.json()["activatedNow"] is True
        assert r_ord.json()["subscription"]["planId"] == "pro"
        pro_exp_dt = datetime.fromisoformat(r_ord.json()["subscription"]["expiresAt"])
        assert timedelta(days=29) < (pro_exp_dt - datetime.now(timezone.utc)) < timedelta(days=31)


def test_tbank_local_sandbox_simulate_and_prod_guard(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    app = create_app(
        _tbank_settings(
            tmp_path,
            "tbank_mock.db",
            terminal_key=None,
            password=None,
            sandbox=True,
            local_mock=True,
        )
    )
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/auth/register",
                json={"username": "tb_sbx", "password": "secret123", "displayName": "Тест Sandbox"},
            ).status_code
            == 200
        )

        # Пополнение в локальном sandbox без сетевых вызовов
        r_top = client.post("/api/payments/topup", json={"amount": 1000, "method": "sbp"})
        assert r_top.status_code == 200, r_top.text
        top_body = r_top.json()
        assert top_body["mode"] == "qr"
        assert top_body["sandbox"] is True
        assert top_body["localMock"] is True
        assert top_body["sbpQrDataUri"].startswith("data:image/svg+xml;base64,")
        intent_id = top_body["intent"]["id"]

        r_sim = client.post("/api/payments/tbank/sandbox/simulate", json={"orderId": intent_id, "status": "CONFIRMED"})
        assert r_sim.status_code == 200, r_sim.text
        assert r_sim.json()["creditedNow"] is True
        assert r_sim.json()["wallet"]["balanceRub"] == 1000

        # Подписка в локальном sandbox
        r_sub = client.post("/api/teacher-agent/subscription/checkout", json={"planId": "pro", "method": "sbp"})
        assert r_sub.status_code == 200, r_sub.text
        order_id = r_sub.json()["orderId"]
        r_sub_sim = client.post(
            "/api/payments/tbank/sandbox/simulate",
            json={"orderId": order_id, "status": "CONFIRMED"},
        )
        assert r_sub_sim.status_code == 200, r_sub_sim.text
        assert r_sub_sim.json()["activatedNow"] is True
        assert r_sub_sim.json()["subscription"]["planId"] == "pro"

    # Вне sandbox (production) simulate запрещён (403)
    prod_app = create_app(
        _tbank_settings(
            tmp_path,
            "tbank_prod_guard.db",
            terminal_key="LiveTermKey99",
            password="live_password",
            sandbox=False,
            local_mock=False,
            env="production",
        )
    )
    with TestClient(prod_app) as prod_client:
        assert (
            prod_client.post(
                "/api/auth/register",
                json={"username": "tb_prod", "password": "secret123", "displayName": "Prod"},
            ).status_code
            == 200
        )
        r_denied = prod_client.post(
            "/api/payments/tbank/sandbox/simulate",
            json={"orderId": "pi-123", "status": "CONFIRMED"},
        )
        assert r_denied.status_code == 403
