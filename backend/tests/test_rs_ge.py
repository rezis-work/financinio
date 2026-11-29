"""End-to-end tests for Georgia RS.ge Live Portal integration, Security & Luna Copilot."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.graphs.advisor_graph import _heuristic_extract_action, _heuristic_route
from app.ai.security import validate_proposed_action
from app.models.audit import AuditLog
from app.models.finance import Account, Transaction
from app.models.notifications import UserNotification
from app.models.rs_ge import RsGeConnection
from app.models.tax import TaxIncomeEntry
from app.models.user import User
from app.services.notification_service import evaluate_user_alerts
from app.services.rs_ge_client import RsGeClient, RsGeSoapError, parse_soap_response
from app.services.rs_ge_service import (
    confirm_rs_invoice,
    confirm_rs_waybill,
    connect_rs_ge,
    decrypt_rs_secret,
    disconnect_rs_ge,
    draft_rs_invoice,
    encrypt_rs_secret,
    get_rs_ge_overview,
    lookup_tin,
    mask_service_user,
    reject_rs_invoice,
    sms_request_activation,
    sms_verify_code,
    sync_and_match_rs_documents,
)


class FakeRsGeClient(RsGeClient):
    """Offline mock RS.ge SOAP client returning realistic ADO.NET/SOAP structures."""

    def __init__(self, *, su: str = "demo:204554815", sp: str = "pass", user_id: int = 135184) -> None:
        super().__init__(su=su, sp=sp, user_id=user_id)
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def check_service_user(self) -> Any:
        self.calls.append(("chek_service_user", {}))
        return {"chek_service_userResult": "true", "un_id": "99001", "s_user_id": "135184"}

    async def get_name_from_tin(self, tin: str) -> Any:
        self.calls.append(("get_name_from_tin", {"tin": tin}))
        return "LTD Georgian Tech Solutions"

    async def get_tp_info_public(self, tp_code: str) -> Any:
        self.calls.append(("GetTPInfoPublic", {"tp_code": tp_code}))
        return {
            "NAME": "LTD Georgian Tech Solutions",
            "LEGAL_FORM": "Individual Entrepreneur",
            "STATUS": "Active",
            "VAT": "1",
            "ADDRESS": "Tbilisi, Rustaveli Ave 12",
        }

    async def get_tp_contacts(self, tp_code: str) -> Any:
        return {"PHONE": "+995599000111", "EMAIL": "billing@geotech.ge"}

    async def get_payer_nace_info(self, said_code: str) -> Any:
        return [{"NACE_CODE": "62.01", "NACE_NAME": "Computer programming activities"}]

    async def get_un_id_from_tin(self, tin: str) -> Any:
        return "77123"

    async def get_comp_act_new(self, said_code: str, start_date: str, end_date: str) -> Any:
        return [
            {"DESC": "Small Business 1% Tax", "DEBT": "125.50", "OVERPAYMENT": "0.00", "PENALTY": "12.40"},
            {"DESC": "Personal Income Tax", "DEBT": "0.00", "OVERPAYMENT": "40.00", "PENALTY": "0.00"},
        ]

    async def get_quick_cash_info(self) -> Any:
        return {"INCOME_AMOUNT": "50000.00", "VAT_AMOUNT": "0.00", "COMP_BALANCE": "125.50"}

    async def get_income_amount(self, year: int) -> Any:
        return {"AMOUNT": "50000.00"}

    async def get_z_report_sum(self, start_date: str, end_date: str) -> Any:
        return {"SUM": "0.00"}

    async def get_buyer_invoices_r(self, un_id: int, status: int = 1) -> Any:
        return [
            {
                "ID": "55441",
                "F_SERIES": "AA",
                "F_NUMBER": "100293",
                "SELLER_TIN": "404111222",
                "SELLER_NAME": "MagtiCom LLC",
                "OPERATION_DT": f"{date.today().isoformat()}T00:00:00",
                "FULL_AMOUNT": "85.00",
                "STATUS": "1",
            }
        ]

    async def get_seller_invoices(self, un_id: int, **kwargs: Any) -> Any:
        return [
            {
                "ID": "55990",
                "F_SERIES": "BB",
                "F_NUMBER": "8821",
                "BUYER_TIN": "405222333",
                "BUYER_NAME": "TBC Cloud Corp",
                "OPERATION_DT": f"{date.today().isoformat()}T00:00:00",
                "FULL_AMOUNT": "4500.00",
                "STATUS": "2",
            }
        ]

    async def get_buyer_invoices(self, un_id: int, **kwargs: Any) -> Any:
        return await self.get_buyer_invoices_r(un_id)

    async def get_buyer_waybills_ex(self, **kwargs: Any) -> Any:
        return [
            {
                "ID": "88012",
                "WAYBILL_NUMBER": "0912837465",
                "SELLER_TIN": "204999888",
                "SELLER_NAME": "Zoommer Georgia",
                "CREATE_DATE": date.today().isoformat(),
                "FULL_AMOUNT": "1299.00",
                "STATUS": "1",
                "IS_CONFIRMED": "0",
            }
        ]

    async def get_buyer_waybills(self, **kwargs: Any) -> Any:
        return await self.get_buyer_waybills_ex(**kwargs)

    async def get_waybills(self, **kwargs: Any) -> Any:
        return []

    async def accept_invoice_status(self, inv_id: int, status: int = 2) -> Any:
        self.calls.append(("acsept_invoice_status", {"inv_id": inv_id, "status": status}))
        return "true"

    async def reject_invoice_status(self, inv_id: int, ref_text: str) -> Any:
        self.calls.append(("ref_invoice_status", {"inv_id": inv_id, "ref_text": ref_text}))
        return "true"

    async def confirm_waybill(self, waybill_id: int) -> Any:
        self.calls.append(("confirm_waybill", {"waybill_id": waybill_id}))
        return "true"

    async def save_invoice_n(self, **kwargs: Any) -> Any:
        self.calls.append(("save_invoice_n", kwargs))
        return {"save_invoice_nResult": "true", "invois_id": "998877"}

    async def save_invoice_desc(self, **kwargs: Any) -> Any:
        self.calls.append(("save_invoice_desc", kwargs))
        return "true"

    async def payer_info_activation(self, said_code: str, status: int = 1) -> Any:
        return "SMS_SENT"

    async def tp_sms_verification(self, said_code: str, sms_code: str) -> Any:
        return "VERIFIED"


def test_fernet_encryption_and_xxe_defense() -> None:
    secret = "demo_subuser:204554815"
    enc = encrypt_rs_secret(secret)
    assert enc != secret
    assert "204554815" not in enc
    assert decrypt_rs_secret(enc) == secret
    assert mask_service_user(secret) == "de***:204554815"

    # XXE entity expansion attack MUST be blocked by defusedxml
    xxe_payload = (
        '<?xml version="1.0"?>'
        '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
        "<soap:Body><get_name_from_tinResponse><get_name_from_tinResult>&xxe;</get_name_from_tinResult>"
        "</get_name_from_tinResponse></soap:Body></soap:Envelope>"
    )
    with pytest.raises(RsGeSoapError):
        parse_soap_response(xxe_payload, "get_name_from_tin")

    # Valid SOAP envelope parses cleanly
    ok_xml = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">'
        "<soap:Body>"
        '<get_name_from_tinResponse xmlns="http://tempuri.org/">'
        "<get_name_from_tinResult>TBC Bank JSC</get_name_from_tinResult>"
        "</get_name_from_tinResponse>"
        "</soap:Body></soap:Envelope>"
    )
    assert parse_soap_response(ok_xml, "get_name_from_tin") == "TBC Bank JSC"


def test_rs_ge_luna_routing_and_hitl_security_validation() -> None:
    assert _heuristic_route("Do I owe any tax penalties on rs.ge right now?") == "rs_ge_specialist"
    assert _heuristic_route("Look up TIN 204554815 VAT status") == "rs_ge_specialist"
    assert _heuristic_route("Confirm invoice #55441 on rs.ge") == "action_proposer"
    assert _heuristic_route("Draft an RS.ge invoice to TIN 204554815 for 3500 GEL") == "action_proposer"

    extracted = _heuristic_extract_action("Confirm invoice #55441", [])
    validated = validate_proposed_action(extracted)
    assert validated["action_type"] == "rs_confirm_invoice"
    assert validated["inv_id"] == 55441

    draft_validated = validate_proposed_action(
        {
            "action_type": "rs_draft_invoice",
            "title": "Draft Invoice",
            "summary": "Save draft",
            "buyer_tin": "204554815",
            "full_amount_gel": 2500,
            "goods_name": "Software Architecture",
        }
    )
    assert draft_validated["buyer_tin"] == "204554815"
    assert draft_validated["full_amount_gel"] == 2500.0

    with pytest.raises(ValueError):
        validate_proposed_action({"action_type": "rs_confirm_invoice", "inv_id": -5})


@pytest.mark.asyncio
async def test_rs_ge_full_lifecycle_reconciliation_matching_and_alerts(
    test_db_session: AsyncSession,
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    user = await test_db_session.scalar(select(User).where(User.email == "alice@financinio.app"))
    assert user is not None

    # Create a GEL bank account + matching outflow transaction (85.00 GEL MagtiCom) + IE tax entry
    acc = Account(
        user_id=user.id,
        name="BOG GEL",
        type="checking",
        currency="GEL",
        current_balance=Decimal("10000.00"),
    )
    test_db_session.add(acc)
    await test_db_session.flush()

    tx_magti = Transaction(
        user_id=user.id,
        account_id=acc.id,
        amount=Decimal("85.00"),
        currency="GEL",
        base_amount=Decimal("85.00"),
        direction="outflow",
        occurred_at=date.today(),
        merchant_raw="MAGTICOM LLC TBILISI",
        merchant_clean="MagtiCom LLC",
        fingerprint="test-magti-85-gel",
        is_transfer=False,
    )
    test_db_session.add(tx_magti)

    ie_entry = TaxIncomeEntry(
        user_id=user.id,
        received_date=date.today(),
        client_name="US SaaS Client",
        amount=Decimal("20000.00"),
        currency="USD",
        nbg_rate=Decimal("2.750000"),
        gel_amount=Decimal("55000.00"),
        tax_rate_pct=Decimal("1.00"),
        tax_due_gel=Decimal("550.00"),
        is_declared=False,
    )
    test_db_session.add(ie_entry)
    await test_db_session.commit()

    fake_rs = FakeRsGeClient()

    # 1. Connect RS.ge & verify encrypted storage + VAT eligibility guard
    status_data = await connect_rs_ge(
        test_db_session,
        user,
        su="alice_rs:204554815",
        sp="SuperSecretRsPass!",
        rs_user_id=135184,
        client_override=fake_rs,
    )
    assert status_data["connected"] is True
    assert status_data["tin"] == "204554815"
    assert status_data["un_id"] == 99001
    assert status_data["is_vat_payer"] is True
    assert status_data["eligibility_guard"]["status"] == "review_recommended"

    db_conn = await test_db_session.scalar(select(RsGeConnection).where(RsGeConnection.user_id == user.id))
    assert db_conn is not None
    assert "SuperSecretRsPass!" not in db_conn.sp_encrypted
    assert "alice_rs:204554815" not in db_conn.su_encrypted

    # 2. Live Overview: Tax Card + Bank vs RS.ge Reconciliation + Pending Inbox
    overview = await get_rs_ge_overview(test_db_session, user, client_override=fake_rs)
    assert overview["connected"] is True
    assert overview["tax_card"]["unpaid_tax_gel"] == "125.50"
    assert overview["tax_card"]["penalties_gel"] == "12.40"
    assert overview["tax_card"]["overpayment_gel"] == "40.00"
    assert overview["reconciliation"]["financinio_ytd_gel"] == "55000.00"
    assert overview["reconciliation"]["rs_declared_income_gel"] == "50000.00"
    assert overview["reconciliation"]["variance_gel"] == "5000.00"
    assert overview["reconciliation"]["status"] == "undeclared_gap"
    assert len(overview["pending_invoices"]) == 1
    assert len(overview["pending_waybills"]) == 1

    # 3. Notification Bell triggers #7 & #8 fire for RS.ge debt/penalties + pending docs
    await evaluate_user_alerts(test_db_session, user, send_emails=False, check_markets=False)
    notifs = (
        await test_db_session.scalars(
            select(UserNotification).where(UserNotification.user_id == user.id)
        )
    ).all()
    titles = [n.title for n in notifs]
    assert any("RS.ge Unpaid Tax / Penalty Alert" in t for t in titles)
    assert any("RS.ge Action Needed" in t for t in titles)

    # 4. Instant TIN lookup
    tin_res = await lookup_tin(test_db_session, user, "204554815", client_override=fake_rs)
    assert tin_res["found"] is True
    assert tin_res["name"] == "LTD Georgian Tech Solutions"
    assert tin_res["un_id"] == 77123

    # 5. Sync & Auto-Match RS.ge docs to bank transactions (MagtiCom 85.00 GEL)
    sync_res = await sync_and_match_rs_documents(test_db_session, user, client_override=fake_rs)
    assert sync_res["synced_count"] >= 3
    assert sync_res["newly_matched_count"] >= 1
    matched_doc = next(d for d in sync_res["documents"] if d["rs_doc_id"] == "55441")
    assert matched_doc["transaction_id"] == str(tx_magti.id)

    # 6. Phase 2 Write Actions (Confirm Invoice, Reject Invoice, Confirm Waybill, Draft Invoice, SMS 2FA)
    c_inv = await confirm_rs_invoice(test_db_session, user, 55441, client_override=fake_rs)
    assert c_inv["ok"] is True

    r_inv = await reject_rs_invoice(
        test_db_session, user, 55442, reason="Duplicate charge", client_override=fake_rs
    )
    assert r_inv["ok"] is True

    c_wb = await confirm_rs_waybill(test_db_session, user, 88012, client_override=fake_rs)
    assert c_wb["ok"] is True

    draft = await draft_rs_invoice(
        test_db_session,
        user,
        buyer_tin="204554815",
        operation_date=date.today().isoformat(),
        goods_name="Cloud Engineering",
        full_amount_gel=3500.0,
        vat_mode="non_taxable",
        client_override=fake_rs,
    )
    assert draft["ok"] is True
    assert draft["invoice_id"] == 998877

    sms_req = await sms_request_activation(test_db_session, user, client_override=fake_rs)
    assert sms_req["ok"] is True
    sms_ver = await sms_verify_code(test_db_session, user, "123456", client_override=fake_rs)
    assert sms_ver["sms_2fa_activated"] is True

    # Verify AuditLog recorded the RS.ge actions
    audits = (
        await test_db_session.scalars(select(AuditLog).where(AuditLog.user_id == user.id))
    ).all()
    audit_actions = {a.action for a in audits}
    assert {
        "rs_ge.connected",
        "rs_ge.invoice_confirmed",
        "rs_ge.invoice_rejected",
        "rs_ge.waybill_confirmed",
        "rs_ge.invoice_drafted",
    }.issubset(audit_actions)

    # 7. API status & documents endpoint check
    api_status = await client.get("/api/v1/rs-ge/status", headers=auth_headers)
    assert api_status.status_code == 200
    assert api_status.json()["connected"] is True

    api_docs = await client.get(
        f"/api/v1/rs-ge/documents?transaction_id={tx_magti.id}", headers=auth_headers
    )
    assert api_docs.status_code == 200
    assert api_docs.json()["count"] == 1

    # 8. Disconnect wipes credentials
    disc = await disconnect_rs_ge(test_db_session, user)
    assert disc["connected"] is False
