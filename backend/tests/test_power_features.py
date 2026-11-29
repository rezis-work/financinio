from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_tax_ie_1pct_autopilot_sync_threshold_and_rs_csv(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "BOG USD", "type": "checking", "currency": "USD", "initial_balance": "0.00"},
        )
    ).json()

    # Log a freelance client inflow in USD
    await client.post(
        "/api/v1/transactions",
        headers=auth_headers,
        json={
            "account_id": acc["id"],
            "amount": "5000.00",
            "currency": "USD",
            "direction": "inflow",
            "occurred_at": date.today().isoformat(),
            "merchant": "Acme Global Client",
            "description": "Invoice #104",
        },
    )

    with patch(
        "app.services.tax_service.fetch_nbg_rate_for_date",
        new=AsyncMock(return_value=(Decimal("2.750000"), "nbg_official_date")),
    ), patch(
        "app.api.v1.tax.fetch_nbg_rate_for_date",
        new=AsyncMock(return_value=(Decimal("2.750000"), "nbg_official_date")),
    ):
        # 1. Auto-sync bank inflows into Tax IE log
        sync_res = (await client.post("/api/v1/tax/sync-inflows", headers=auth_headers)).json()
        assert sync_res["imported_count"] == 1

        # 2. Manual IE invoice entry in EUR
        ent = await client.post(
            "/api/v1/tax/entries",
            headers=auth_headers,
            json={
                "received_date": date.today().isoformat(),
                "client_name": "Berlin SaaS GmbH",
                "invoice_ref": "INV-2026-09",
                "amount": "2000.00",
                "currency": "EUR",
                "nbg_rate_override": "2.95",
            },
        )
        assert ent.status_code == 201
        edata = ent.json()
        # 2000 * 2.95 = 5900 GEL -> 1% = 59.00 GEL
        assert float(edata["gel_amount"]) == pytest.approx(5900.0, rel=1e-3)
        assert float(edata["tax_due_gel"]) == pytest.approx(59.0, rel=1e-3)

        # 3. Summary checks YTD turnover & 500,000 GEL threshold
        summary = (await client.get("/api/v1/tax/summary", headers=auth_headers)).json()
        # 5000 * 2.75 (13750) + 5900 = 19650 GEL -> 1% = 196.50 GEL
        assert float(summary["ytd_gel_turnover"]) == pytest.approx(19650.0, rel=1e-2)
        assert float(summary["ytd_tax_gel"]) == pytest.approx(196.5, rel=1e-2)
        assert float(summary["annual_threshold_gel"]) == 500000.0
        assert summary["threshold_pct"] == pytest.approx(3.93, rel=1e-2)
        assert len(summary["monthly_breakdown"]) == 12

        # 4. Mark declared
        upd = await client.patch(
            f"/api/v1/tax/entries/{edata['id']}",
            headers=auth_headers,
            json={"is_declared": True},
        )
        assert upd.status_code == 200
        assert upd.json()["is_declared"] is True

        # 5. Export RS.ge CSV
        csv_resp = await client.get("/api/v1/tax/export/rs-csv", headers=auth_headers)
        assert csv_resp.status_code == 200
        assert "Berlin SaaS GmbH" in csv_resp.text
        assert "Acme Global Client" in csv_resp.text
        assert "19650.00" in csv_resp.text


@pytest.mark.asyncio
async def test_splits_and_iou_tracker_equal_split_partial_and_full_settlement(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "Main GEL", "type": "checking", "currency": "USD", "initial_balance": "1000.00"},
        )
    ).json()

    tx = (
        await client.post(
            "/api/v1/transactions",
            headers=auth_headers,
            json={
                "account_id": acc["id"],
                "amount": "400.00",
                "currency": "USD",
                "direction": "outflow",
                "occurred_at": date.today().isoformat(),
                "merchant": "Shavi Lomi Dinner",
            },
        )
    ).json()

    # Split $400 equally across 4 people (self + 3 friends -> $100 each!)
    cr = await client.post(
        "/api/v1/splits",
        headers=auth_headers,
        json={
            "transaction_id": tx["id"],
            "title": "Shavi Lomi Group Dinner",
            "total_amount": "400.00",
            "currency": "USD",
            "direction": "owed_to_me",
            "include_self_in_equal_split": True,
            "participants": [
                {"counterparty": "Giorgi"},
                {"counterparty": "Nino"},
                {"counterparty": "Luka"},
            ],
        },
    )
    assert cr.status_code == 201
    created_items = cr.json()["items"]
    assert len(created_items) == 3
    assert float(created_items[0]["share_amount"]) == 100.0

    overview = (await client.get("/api/v1/splits", headers=auth_headers)).json()
    assert float(overview["total_owed_to_me"]) == 300.0
    assert overview["open_count"] == 3
    assert len(overview["by_person"]) == 3

    # Giorgi pays $40 partial, then $60 final with reimbursement logged into account
    giorgi_id = created_items[0]["id"]
    p1 = (
        await client.post(
            f"/api/v1/splits/{giorgi_id}/settle",
            headers=auth_headers,
            json={"amount": "40.00"},
        )
    ).json()
    assert p1["item"]["status"] == "partial"
    assert float(p1["item"]["remaining_amount"]) == 60.0

    p2 = (
        await client.post(
            f"/api/v1/splits/{giorgi_id}/settle",
            headers=auth_headers,
            json={"record_reimbursement_account_id": acc["id"]},
        )
    ).json()
    assert p2["item"]["status"] == "settled"
    assert p2["reimbursement_transaction_id"] is not None

    overview_after = (await client.get("/api/v1/splits", headers=auth_headers)).json()
    assert float(overview_after["total_owed_to_me"]) == 200.0
    assert overview_after["open_count"] == 2


@pytest.mark.asyncio
async def test_analytics_spending_heatmap_merchant_intelligence_and_cfo_report(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "Checking", "type": "checking", "currency": "USD", "initial_balance": "5000.00"},
        )
    ).json()

    today = date.today()
    for offset, merch, amt in [
        (0, "Wolt Delivery", "35.00"),
        (2, "Wolt Delivery", "42.50"),
        (5, "Entree Bakery", "18.00"),
        (100, "Wolt Delivery", "25.00"),
    ]:
        await client.post(
            "/api/v1/transactions",
            headers=auth_headers,
            json={
                "account_id": acc["id"],
                "amount": amt,
                "currency": "USD",
                "direction": "outflow",
                "occurred_at": (today - timedelta(days=offset)).isoformat(),
                "merchant": merch,
            },
        )

    analytics = (await client.get("/api/v1/analytics/overview?days=180", headers=auth_headers)).json()
    assert analytics["days"] == 180
    assert len(analytics["heatmap"]) == 180
    assert len(analytics["weekday_breakdown"]) == 7
    assert analytics["total_no_spend_days"] == 176
    assert analytics["longest_no_spend_streak"] >= 50
    assert len(analytics["merchants"]) == 2
    assert analytics["merchants"][0]["merchant"] == "Wolt Delivery"
    assert analytics["merchants"][0]["order_count"] == 3
    # Last 90d = 77.50 vs prior 90d = 25.00 -> +210.0% QoQ
    assert analytics["merchants"][0]["qoq_change_pct"] == pytest.approx(210.0, rel=1e-2)

    report = (await client.get("/api/v1/analytics/cfo-report", headers=auth_headers)).json()
    assert report["period"] == today.strftime("%Y-%m")
    assert "health_score" in report
    assert "net_worth" in report
    assert "tax_ie" in report
