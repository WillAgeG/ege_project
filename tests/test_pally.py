"""Тесты платежей и выплат Pally (pally.info / pal24.pro): счета, MD5 Postback, подписки и Payout API."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

from fastapi.testclient import TestClient
import httpx

from backend.config import PaymentsConfig, PayoutsConfig, Settings
from backend.main import create_app
from backend.pally import compute_pally_signature, normalize_pally_status, verify_pally_signature
from tests.pg_test_utils import get_test_pg_url


def _pally_settings(
    tmp_path: Path,
    name: str = "pally.db",
    *,
    shop_id: str = "shop_pally_123",
    token: str = "pally_secret_tok_999",
    payout_token: str | None = "pally_payout_tok_888",
    admin_token: str = "pl-admin-secret",
    payer_pays_commission: bool = False,
) -> Settings:
    return Settings(
        data_dir=tmp_path,
        database_url=get_test_pg_url(tmp_path / name),
        dev_demo_mode=False,
        admin_api_token=admin_token,
        public_base_url="https://vektor-ege.example.com",
        payments=PaymentsConfig(
            provider="pally",
            pally_shop_id=shop_id,
            pally_api_token=token,
            pally_api_url="https://pal24.pro/api/v1",
            pally_payer_pays_commission=payer_pays_commission,
        ),
        payouts=PayoutsConfig(
            provider="pally" if payout_token else "manual",
            pally_api_token=payout_token,
            pally_api_url="https://pal24.pro/api/v1",
            auto_dispatch=True,
            auto_max_rub=15_000,
            antifraud_min_lessons=1,
        ),
    )


def test_pally_config_signature_and_status_helpers(monkeypatch) -> None:
    from backend.config import load_payments_config, load_payouts_config

    sig = compute_pally_signature("1000.00", "pi-abc123", "tok_123")
    assert verify_pally_signature("1000.00", "pi-abc123", sig, "tok_123") is True
    assert verify_pally_signature("1000.00", "pi-abc123", sig.lower(), "tok_123") is True
    assert verify_pally_signature("1001.00", "pi-abc123", sig, "tok_123") is False
    assert verify_pally_signature("1000.00", "pi-abc123", "", "tok_123") is False

    assert normalize_pally_status("SUCCESS") == "succeeded"
    assert normalize_pally_status("OVERPAID") == "succeeded"
    assert normalize_pally_status("FAIL") == "canceled"
    assert normalize_pally_status("NEW") == "pending"

    monkeypatch.setenv("PAYMENTS_PROVIDER", "auto")
    monkeypatch.setenv("PALLY_SHOP_ID", "sh_1")
    monkeypatch.setenv("PALLY_API_TOKEN", "tk_1")
    monkeypatch.delenv("YOOKASSA_SHOP_ID", raising=False)
    monkeypatch.delenv("YOOKASSA_SECRET_KEY", raising=False)
    monkeypatch.setenv("PAYOUTS_PROVIDER", "auto")
    monkeypatch.delenv("PALLY_PAYOUT_API_TOKEN", raising=False)
    p_cfg = load_payments_config()
    po_cfg = load_payouts_config()
    assert p_cfg.pally_configured is True
    assert p_cfg.active_provider == "pally"
    # Токен приёма платежей не должен автоматически включать автовыплаты
    assert po_cfg.pally_payouts_configured is False
    assert po_cfg.active_provider == "manual"

    monkeypatch.setenv("PAYOUTS_PROVIDER", "pally")
    po_cfg2 = load_payouts_config()
    assert po_cfg2.pally_payouts_configured is True
    assert po_cfg2.active_provider == "pally"


def test_pally_bill_webhook_idempotency_sync_and_subscription(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("TA_ENFORCE_SUBSCRIPTION", "1")
    shop_id = "shop_vec_1"
    api_token = "secret_pally_token"
    admin_tok = "pl-admin-tok"
    app = create_app(
        _pally_settings(
            tmp_path,
            "pally_pay.db",
            shop_id=shop_id,
            token=api_token,
            payout_token=None,
            admin_token=admin_tok,
        )
    )

    remote_bills: dict[str, dict[str, Any]] = {}
    recorded_creates: list[dict[str, str]] = []

    def pally_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == f"Bearer {api_token}"
        path = request.url.path
        if request.method == "POST" and path == "/api/v1/bill/create":
            parsed = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            recorded_creates.append(parsed)
            assert parsed["shop_id"] == shop_id
            bid = f"3P1pBill{len(remote_bills) + 1}"
            remote_bills[bid] = {
                "id": bid,
                "order_id": parsed["order_id"],
                "status": "NEW",
                "amount": parsed["amount"],
                "currency_in": "RUB",
            }
            return httpx.Response(
                200,
                json={
                    "success": "true",
                    "bill_id": bid,
                    "link_url": f"https://pally.info/link/{bid}",
                    "link_page_url": f"https://pally.info/transfer/{bid}",
                },
            )
        if request.method == "GET" and path == "/api/v1/bill/status":
            bid = request.url.params.get("id", "")
            bill = remote_bills.get(bid)
            if not bill:
                return httpx.Response(404, json={"success": False, "message": "Not found"})
            return httpx.Response(200, json={"success": True, **bill})
        return httpx.Response(404)

    with TestClient(app) as client:
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(pally_handler))

        assert (
            client.post(
                "/api/auth/register",
                json={"username": "pl_stu", "password": "secret123", "displayName": "Иван К."},
            ).status_code
            == 200
        )

        # 1. /api/me и /api/admin/ops отражают pally без требования 54-ФЗ ЮKassa чека
        me = client.get("/api/me").json()
        assert me["payments"]["provider"] == "pally"
        assert me["payments"]["enabled"] is True
        assert me["payments"]["pallyEnabled"] is True
        assert me["payments"]["receiptEnabled"] is False

        ops = client.get("/api/admin/ops", headers={"X-Admin-Token": admin_tok})
        assert ops.status_code == 200
        assert ops.json()["payments"]["provider"] == "pally"
        assert ops.json()["payments"]["pallyConfigured"] is True

        # 2. Создаём пополнение СБП (без receiptEmail — Pally не требует 54-ФЗ формы ЮKassa)
        r_top = client.post(
            "/api/payments/topup",
            json={"amount": 1000, "method": "sbp", "returnPath": "/#market"},
        )
        assert r_top.status_code == 200, r_top.text
        body1 = r_top.json()
        assert body1["mode"] == "redirect"
        assert body1["provider"] == "pally"
        assert body1["confirmationUrl"] == "https://pally.info/transfer/3P1pBill1"
        intent1 = body1["intent"]
        assert intent1["totalRub"] == 1000
        assert recorded_creates[-1]["order_id"] == intent1["id"]
        assert recorded_creates[-1]["payer_pays_commission"] == "0"

        # 3. Webhook с битой подписью отклонён с 403
        r_bad_sig = client.post(
            "/api/payments/pally/webhook",
            data={
                "Status": "SUCCESS",
                "InvId": intent1["id"],
                "OutSum": "1000.00",
                "CurrencyIn": "RUB",
                "TrsId": "3P1pBill1",
                "SignatureValue": "DEADBEEF000000000000000000000000",
            },
        )
        assert r_bad_sig.status_code == 403
        assert r_bad_sig.json()["detail"]["code"] == "invalid_signature"

        # 4. Валидный form-urlencoded webhook зачисляет баланс, повторный дубликат не начисляет дважды
        good_sig = compute_pally_signature("1000.00", intent1["id"], api_token)
        r_wh1 = client.post(
            "/api/payments/pally/webhook",
            data={
                "Status": "SUCCESS",
                "InvId": intent1["id"],
                "OutSum": "1000.00",
                "CurrencyIn": "RUB",
                "TrsId": "3P1pBill1",
                "SignatureValue": good_sig,
            },
        )
        assert r_wh1.status_code == 200
        assert r_wh1.json()["status"] == "succeeded"
        assert r_wh1.json()["creditedNow"] is True

        r_wh_dup = client.post(
            "/api/payments/pally/webhook",
            json={
                "Status": "SUCCESS",
                "InvId": intent1["id"],
                "OutSum": "1000.00",
                "CurrencyIn": "RUB",
                "TrsId": "3P1pBill1",
                "SignatureValue": good_sig,
            },
        )
        assert r_wh_dup.status_code == 200
        assert r_wh_dup.json()["creditedNow"] is False

        r_chk = client.get(f"/api/payments/intents/{intent1['id']}")
        assert r_chk.status_code == 200
        assert r_chk.json()["wallet"]["balanceRub"] == 1000

        # 5. Сверка статуса через GET /api/payments/intents/{id} и /api/admin/payments/{id}/sync
        r_top2 = client.post("/api/payments/topup", json={"amount": 500, "method": "card"})
        assert r_top2.status_code == 200
        intent2 = r_top2.json()["intent"]
        assert intent2["totalRub"] == 515  # +3% карты РФ
        remote_bills["3P1pBill2"]["status"] = "SUCCESS"

        r_sync = client.post(
            f"/api/admin/payments/{intent2['id']}/sync",
            headers={"X-Admin-Token": admin_tok},
        )
        assert r_sync.status_code == 200
        assert r_sync.json()["creditedNow"] is True
        assert r_sync.json()["wallet"]["balanceRub"] == 1500

        # 5b. Заниженная сумма OutSum в webhook помечает платёж canceled (amount_mismatch) без зачисления
        r_top3 = client.post("/api/payments/topup", json={"amount": 500, "method": "sbp"})
        assert r_top3.status_code == 200
        intent3 = r_top3.json()["intent"]
        underpay_sig = compute_pally_signature("200.00", intent3["id"], api_token)
        r_under = client.post(
            "/api/payments/pally/webhook",
            data={
                "Status": "SUCCESS",
                "InvId": intent3["id"],
                "OutSum": "200.00",
                "CurrencyIn": "RUB",
                "TrsId": "3P1pBill3",
                "SignatureValue": underpay_sig,
            },
        )
        assert r_under.status_code == 200
        under_body = r_under.json()
        assert under_body["creditedNow"] is False
        assert under_body["status"] == "canceled"
        chk3 = client.get(f"/api/payments/intents/{intent3['id']}").json()
        assert chk3["intent"]["status"] == "canceled"
        assert chk3["wallet"]["balanceRub"] == 1500

        # 6. Оформление подписки ИИ через Pally и активация по webhook
        r_sub = client.post(
            "/api/teacher-agent/subscription/checkout",
            json={"planId": "start", "method": "sbp"},
        )
        assert r_sub.status_code == 200, r_sub.text
        sub_body = r_sub.json()
        assert sub_body["mode"] == "pally"
        assert sub_body["activated"] is False
        sub_create = recorded_creates[-1]
        assert sub_create["order_id"].startswith("sub-")
        sub_sig = compute_pally_signature(sub_create["amount"], sub_create["order_id"], api_token)
        r_sub_wh = client.post(
            "/api/payments/pally/webhook",
            data={
                "Status": "SUCCESS",
                "InvId": sub_create["order_id"],
                "OutSum": sub_create["amount"],
                "CurrencyIn": "RUB",
                "TrsId": sub_body["paymentId"],
                "custom": sub_create["custom"],
                "SignatureValue": sub_sig,
            },
        )
        assert r_sub_wh.status_code == 200
        assert r_sub_wh.json()["subscriptionPlan"] == "start"
        ta_st = client.get("/api/teacher-agent/state").json()
        assert ta_st["subscription"]["planId"] == "start"


def test_pally_payout_dispatch_sbp_banks_and_webhook(tmp_path: Path) -> None:
    payout_tok = "pally_payout_secret"
    app = create_app(
        _pally_settings(
            tmp_path,
            "pally_payout.db",
            token="pally_pay_secret",
            payout_token=payout_tok,
        )
    )
    created_payouts: list[dict[str, str]] = []

    def pally_payout_handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == f"Bearer {payout_tok}"
        path = request.url.path
        if request.method == "GET" and path == "/api/v1/payout/dictionaries/sbp_banks":
            return httpx.Response(
                200,
                json={"success": True, "items": [{"id": "100000000111", "name": "Сбербанк"}]},
            )
        if request.method == "POST" and path == "/api/v1/payout/regular/create":
            parsed = {k: v[0] for k, v in parse_qs(request.content.decode("utf-8")).items()}
            created_payouts.append(parsed)
            return httpx.Response(
                200,
                json={"success": True, "id": "pally-po-1", "status": "PENDING"},
            )
        return httpx.Response(404)

    with TestClient(app) as c_tut, TestClient(app) as c_stu:
        app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(pally_payout_handler))

        assert c_tut.post(
            "/api/auth/register",
            json={"username": "tut_pl", "password": "secret123", "role": "tutor", "displayName": "Мария П."},
        ).status_code == 200
        assert c_stu.post(
            "/api/auth/register",
            json={"username": "stu_pl", "password": "secret123", "displayName": "Денис К."},
        ).status_code == 200

        prof = c_tut.put(
            "/api/tutor/profile",
            json={
                "name": "Мария Петрова",
                "subject": "bio",
                "subjects": ["bio"],
                "city": "Якутск",
                "price": 2000,
                "slots": {"1": ["14:00"]},
            },
        )
        assert prof.status_code == 200
        tid = prof.json()["tutor"]["id"]

        stu_uid = c_stu.get("/api/me").json()["user"]["id"]
        app.state.db.topup_wallet(stu_uid, amount_rub=5000, method="sbp")
        bk = c_stu.post(
            "/api/bookings",
            json={
                "tutorId": tid,
                "studentName": "Денис К.",
                "subject": "Биология",
                "city": "Якутск",
                "dayIso": "2026-11-16",
                "hour": "14:00",
                "offerPrice": 2000,
            },
        ).json()["booking"]["id"]
        assert c_tut.post(f"/api/bookings/{bk}/accept").status_code == 200
        assert c_tut.post(f"/api/bookings/{bk}/complete").status_code == 200

        banks_resp = c_tut.get("/api/payouts/sbp-banks")
        assert banks_resp.status_code == 200
        assert banks_resp.json()["provider"] == "pally"
        assert banks_resp.json()["banks"][0]["name"] == "Сбербанк"

        r_po = c_tut.post(
            "/api/tutor/payouts",
            json={
                "amount": 1880,
                "method": "sbp",
                "bank": "Сбербанк",
                "phone": "+7 (914) 210-01-99",
                "npdReceipt": False,
            },
        )
        assert r_po.status_code == 200, r_po.text
        po = r_po.json()["payout"]
        assert po["provider"] == "pally"
        assert po["providerPayoutId"] == "pally-po-1"
        assert created_payouts[-1]["account_type"] == "sbp"
        assert created_payouts[-1]["account_identifier"] == "79142100199"

        po_sig = compute_pally_signature("1880.00", po["id"], payout_tok)
        r_wh = c_tut.post(
            "/api/payouts/pally/webhook",
            data={
                "Status": "SUCCESS",
                "InvId": po["id"],
                "OutSum": "1880.00",
                "TrsId": "pally-po-1",
                "SignatureValue": po_sig,
            },
        )
        assert r_wh.status_code == 200
        assert r_wh.json()["status"] == "succeeded"


def test_pally_post_return_redirects(tmp_path: Path) -> None:
    app = create_app(_pally_settings(tmp_path, "pally_post_redir.db"))
    with TestClient(app) as client:
        r_ok = client.post("/?pay_status=success", data={"InvId": "pi-test12345"}, follow_redirects=False)
        assert r_ok.status_code == 303
        assert r_ok.headers["location"] == "/?pay_status=success&payment_intent=pi-test12345"

        r_fail = client.post("/?pay_status=fail", follow_redirects=False)
        assert r_fail.status_code == 303
        assert r_fail.headers["location"] == "/?pay_status=fail"
