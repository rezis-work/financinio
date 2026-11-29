"""End-to-end tests for all 6 Georgian Accounting & Bookkeeping Suite features."""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Account, Transaction
from app.models.notifications import UserNotification
from app.models.user import User
from app.services.notification_service import evaluate_user_alerts


@pytest.mark.asyncio
async def test_all_six_accounting_features_end_to_end(
    test_db_session: AsyncSession,
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    user = await test_db_session.scalar(select(User).where(User.email == "alice@financinio.app"))
    assert user is not None

    # Create checking + tax reserve accounts and sample SaaS + personal outflows
    acc_main = Account(
        user_id=user.id,
        name="BOG Main GEL",
        type="checking",
        currency="GEL",
        current_balance=Decimal("25000.00"),
    )
    acc_tax = Account(
        user_id=user.id,
        name="RS.ge Tax Reserve",
        type="savings",
        currency="GEL",
        current_balance=Decimal("500.00"),
    )
    test_db_session.add_all([acc_main, acc_tax])
    await test_db_session.flush()

    today = date.today()
    test_db_session.add_all(
        [
            Transaction(
                user_id=user.id,
                account_id=acc_main.id,
                amount=Decimal("200.00"),
                currency="USD",
                base_amount=Decimal("200.00"),
                direction="outflow",
                occurred_at=today,
                merchant_raw="OPENAI *CHATGPT API",
                merchant_clean="OpenAI",
                fingerprint="fp-openai-200",
                is_transfer=False,
            ),
            Transaction(
                user_id=user.id,
                account_id=acc_main.id,
                amount=Decimal("100.00"),
                currency="GEL",
                base_amount=Decimal("100.00"),
                direction="outflow",
                occurred_at=today,
                merchant_raw="WOLT TBILISI",
                merchant_clean="Wolt",
                fingerprint="fp-wolt-100",
                is_transfer=False,
            ),
        ]
    )
    await test_db_session.commit()

    # 0. Update business / invoice / accountant profile in Tax Settings
    set_resp = await client.patch(
        "/api/v1/tax/settings",
        headers=auth_headers,
        json={
            "business_name": "IE Alice Mercer Tech",
            "business_address": "Tbilisi, Vera",
            "bank_name": "Bank of Georgia",
            "iban_gel": "GE29BG0000000123456789",
            "iban_usd": "GE29BG0000000987654321",
            "swift_code": "BAGAGE22",
            "accountant_email": "accountant@linedevltd.com",
            "taxpayer_id": "01024012345",
        },
    )
    assert set_resp.status_code == 200
    assert set_resp.json()["business_name"] == "IE Alice Mercer Tech"

    # 1. Feature #1: Bilingual EN/KA Client Invoice + Printable HTML + Mark Paid -> auto-logs 1% IE entry
    inv_resp = await client.post(
        "/api/v1/accounting/invoices",
        headers=auth_headers,
        json={
            "language": "bilingual",
            "client_name": "Tbilisi Fintech LLC",
            "client_email": "ap@tbilisifintech.ge",
            "client_tin": "404555666",
            "is_georgian_client": True,
            "issue_date": today.isoformat(),
            "due_date": (today + timedelta(days=14)).isoformat(),
            "currency": "GEL",
            "vat_rate_pct": "0.00",
            "items": [
                {"description": "Backend Architecture Sprint", "quantity": 1, "unit": "sprint", "unit_price": "85000.00"}
            ],
            "notes": "Thank you for your business!",
        },
    )
    assert inv_resp.status_code == 201, inv_resp.text
    inv_id = inv_resp.json()["id"]
    assert inv_resp.json()["total_amount"] == "85000.00"

    html_resp = await client.get(f"/api/v1/accounting/invoices/{inv_id}/print-html", headers=auth_headers)
    assert html_resp.status_code == 200
    assert "ინვოისი" in html_resp.text
    assert "GE29BG0000000123456789" in html_resp.text

    paid_resp = await client.post(
        f"/api/v1/accounting/invoices/{inv_id}/mark-paid",
        headers=auth_headers,
        json={"paid_date": today.isoformat(), "account_id": str(acc_main.id)},
    )
    assert paid_resp.status_code == 200
    assert paid_resp.json()["invoice"]["status"] == "paid"
    assert paid_resp.json()["invoice"]["tax_income_entry_id"] is not None

    # Create a second overdue sent invoice to verify AR overdue alert
    overdue_resp = await client.post(
        "/api/v1/accounting/invoices",
        headers=auth_headers,
        json={
            "client_name": "Late US Client Inc.",
            "issue_date": (today - timedelta(days=30)).isoformat(),
            "due_date": (today - timedelta(days=5)).isoformat(),
            "currency": "USD",
            "items": [{"description": "Advisory", "quantity": 1, "unit": "month", "unit_price": "1500.00"}],
        },
    )
    assert overdue_resp.status_code == 201
    overdue_id = overdue_resp.json()["id"]
    st_upd = await client.patch(
        f"/api/v1/accounting/invoices/{overdue_id}/status?new_status=sent", headers=auth_headers
    )
    assert st_upd.status_code == 200
    assert st_upd.json()["status"] == "overdue"

    # 3. Feature #3: Auto-tag SaaS/Business expenses + Business P&L + Regime Comparator
    autotag_resp = await client.post("/api/v1/accounting/expenses/auto-tag", headers=auth_headers)
    assert autotag_resp.status_code == 200
    assert autotag_resp.json()["newly_tagged_business"] == 1
    assert autotag_resp.json()["newly_tagged_reverse_charge_vat"] == 1

    pnl_resp = await client.get(f"/api/v1/accounting/pnl?year={today.year}", headers=auth_headers)
    assert pnl_resp.status_code == 200
    pnl = pnl_resp.json()
    assert Decimal(pnl["gross_revenue_gel"]) == Decimal("85000.00")
    assert Decimal(pnl["business_expenses_gel"]) > Decimal("0.00")
    assert pnl["recommended_regime"] == "ie_1pct"
    assert len(pnl["regime_comparison"]) == 3

    # 4. Feature #4: Georgia 100k GEL VAT Rolling Cap (85k = 85% warning!) & 18% Reverse-Charge VAT
    vat_resp = await client.get("/api/v1/accounting/vat-radar", headers=auth_headers)
    assert vat_resp.status_code == 200
    vat = vat_resp.json()
    assert Decimal(vat["domestic_taxable_12m_gel"]) == Decimal("85000.00")
    assert vat["vat_alert_level"] == "warning"
    assert Decimal(vat["reverse_charge_ytd_vat_gel"]) > Decimal("0.00")
    assert len(vat["reverse_charge_items"]) == 1

    # Verify Notification Bell triggers #9 (VAT 100k warning + overdue client invoice)
    await evaluate_user_alerts(test_db_session, user, send_emails=False, check_markets=False)
    notifs = (
        await test_db_session.scalars(select(UserNotification).where(UserNotification.user_id == user.id))
    ).all()
    titles = [n.title for n in notifs]
    assert any("100,000 ₾ VAT Cap Alert" in t for t in titles)
    assert any("Overdue Client Invoice" in t for t in titles)

    # 2. Feature #2: 1-Click Monthly Accountant Pack (Excel .xlsx + ZIP)
    xlsx_resp = await client.get(
        f"/api/v1/accounting/accountant-pack/export?year={today.year}&fmt=xlsx", headers=auth_headers
    )
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    assert wb.sheetnames == ["Summary & PnL", "Income & NBG Rates", "Business Expenses", "RS.ge Documents"]

    zip_resp = await client.get(
        f"/api/v1/accounting/accountant-pack/export?year={today.year}&fmt=zip", headers=auth_headers
    )
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert any(n.endswith(".xlsx") for n in names)
        assert any(n.endswith(".csv") for n in names)

    # 5. Feature #5: Georgian Tax Compliance Calendar + Filing Archive (Property Tax >40k applies!)
    cal_resp = await client.get(f"/api/v1/accounting/calendar?year={today.year}", headers=auth_headers)
    assert cal_resp.status_code == 200
    cal = cal_resp.json()
    assert cal["property_tax_40k_applies"] is True
    assert cal["total_deadlines"] == 15

    first_item = cal["items"][0]
    upd_cal = await client.put(
        f"/api/v1/accounting/calendar/{first_item['period_key']}",
        headers=auth_headers,
        json={
            "filing_type": first_item["filing_type"],
            "title": first_item["title"],
            "due_date": first_item["due_date"],
            "status": "filed",
            "rs_confirmation_number": "RS-DECL-992817",
            "tax_amount_gel": "850.00",
        },
    )
    assert upd_cal.status_code == 200
    assert upd_cal.json()["rs_confirmation_number"] == "RS-DECL-992817"

    # 6. Feature #6: Client Payment Split & Tax-Reserve Transfer ("Owner's Safe Draw")
    split_resp = await client.get(
        "/api/v1/accounting/payment-split?amount=5000&currency=USD", headers=auth_headers
    )
    assert split_resp.status_code == 200
    buckets = {b["key"]: b for b in split_resp.json()["buckets"]}
    assert buckets["tax_reserve"]["pct"] == 1.0
    assert buckets["personal_draw"]["pct"] == 64.0

    xfer_resp = await client.post(
        "/api/v1/accounting/payment-split/log-transfer",
        headers=auth_headers,
        json={
            "from_account_id": str(acc_main.id),
            "to_account_id": str(acc_tax.id),
            "amount": "850.00",
            "note": "November 1% RS.ge Tax Reserve",
        },
    )
    assert xfer_resp.status_code == 200
    assert xfer_resp.json()["ok"] is True
