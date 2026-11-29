from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.services.market_data_service import Candle, MarketQuoteChart, NbgForexRate


def _mock_nbg_rates() -> list[NbgForexRate]:
    return [
        NbgForexRate("USD", "US Dollar", 1, 2.75, 2.75, 0.02, 0.73, date.today().isoformat()),
        NbgForexRate("EUR", "Euro", 1, 2.95, 2.95, -0.01, -0.34, date.today().isoformat()),
        NbgForexRate("GBP", "British Pound", 1, 3.48, 3.48, 0.01, 0.29, date.today().isoformat()),
    ]


def _mock_charts(symbols: list[str], **_kwargs) -> dict[str, MarketQuoteChart]:
    out: dict[str, MarketQuoteChart] = {}
    prices = {"NVDA": 140.0, "VOO": 520.0, "BTC-USD": 92000.0}
    for s in symbols:
        p = prices.get(s.upper(), 100.0)
        out[s] = MarketQuoteChart(
            symbol=s,
            display_name=s,
            asset_type="crypto" if s.endswith("-USD") else "stock",
            currency="USD",
            price=p,
            previous_close=p * 0.98,
            change=round(p * 0.02, 4),
            change_pct=2.04,
            candles=[Candle(date.today().isoformat(), p * 0.98, p * 1.01, p * 0.97, p, 1000.0)],
        )
    return out


@pytest.mark.asyncio
async def test_feature1_live_fx_rates_accounts_summary_and_auto_conversion(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    with patch(
        "app.services.fx_service.fetch_nbg_forex_rates",
        new=AsyncMock(return_value=_mock_nbg_rates()),
    ):
        # 1. FX rates table
        rates_resp = await client.get("/api/v1/fx/rates?base=GEL", headers=auth_headers)
        assert rates_resp.status_code == 200
        rdata = rates_resp.json()
        assert rdata["base_currency"] == "GEL"
        assert rdata["source"] == "nbg_official"
        assert rdata["rates_to_base"]["USD"] == pytest.approx(2.75, rel=1e-3)
        assert len(rdata["ticker"]) == 4

        # 2. Multi-currency accounts summary
        acc_usd = (
            await client.post(
                "/api/v1/accounts",
                headers=auth_headers,
                json={"name": "USD Savings", "type": "savings", "currency": "USD", "initial_balance": "1000.00"},
            )
        ).json()
        acc_eur = (
            await client.post(
                "/api/v1/accounts",
                headers=auth_headers,
                json={"name": "EUR Checking", "type": "checking", "currency": "EUR", "initial_balance": "500.00"},
            )
        ).json()

        fx_summary = (
            await client.get("/api/v1/fx/accounts-summary?display_currency=GEL", headers=auth_headers)
        ).json()
        assert fx_summary["display_currency"] == "GEL"
        assert len(fx_summary["accounts"]) == 2
        # 1000 USD * 2.75 + 500 EUR * 2.95 = 2750 + 1475 = 4225 GEL
        assert float(fx_summary["total_net_converted"]) == pytest.approx(4225.0, rel=1e-2)

        # 3. Auto-FX conversion on foreign-currency transaction (user base is USD, tx is EUR)
        tx = (
            await client.post(
                "/api/v1/transactions",
                headers=auth_headers,
                json={
                    "account_id": acc_eur["id"],
                    "amount": "100.00",
                    "currency": "EUR",
                    "direction": "outflow",
                    "occurred_at": date.today().isoformat(),
                    "merchant": "Paris Cafe",
                },
            )
        ).json()
        # 1 EUR = 2.95 / 2.75 USD = ~1.072727 USD
        assert float(tx["fx_rate"]) == pytest.approx(2.95 / 2.75, rel=1e-2)
        assert float(tx["base_amount"]) == pytest.approx(107.27, rel=1e-2)

        # 4. Revalue endpoint runs cleanly
        reval = await client.post("/api/v1/fx/revalue-transactions", headers=auth_headers)
        assert reval.status_code == 200
        assert reval.json()["total_foreign_transactions"] >= 1
        assert acc_usd["id"]


@pytest.mark.asyncio
async def test_feature2_cashflow_calendar_and_mark_paid(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "Main Checking", "type": "checking", "currency": "USD", "initial_balance": "800.00"},
        )
    ).json()

    due_soon = (date.today() + timedelta(days=3)).isoformat()
    payday = (date.today() + timedelta(days=10)).isoformat()

    rent = (
        await client.post(
            "/api/v1/recurring",
            headers=auth_headers,
            json={
                "account_id": acc["id"],
                "merchant_name": "Apartment Rent",
                "amount": "700.00",
                "currency": "USD",
                "direction": "outflow",
                "cadence": "monthly",
                "next_due_date": due_soon,
                "is_subscription": False,
            },
        )
    ).json()

    await client.post(
        "/api/v1/recurring",
        headers=auth_headers,
        json={
            "account_id": acc["id"],
            "merchant_name": "Salary Deposit",
            "amount": "3000.00",
            "currency": "USD",
            "direction": "inflow",
            "cadence": "monthly",
            "next_due_date": payday,
            "is_subscription": False,
        },
    )

    with patch(
        "app.services.fx_service.fetch_nbg_forex_rates",
        new=AsyncMock(return_value=_mock_nbg_rates()),
    ):
        cal_resp = await client.get("/api/v1/recurring/calendar?days=30", headers=auth_headers)
        assert cal_resp.status_code == 200
        cal = cal_resp.json()
        assert cal["days"] == 30
        assert len(cal["calendar"]) == 30
        assert float(cal["starting_liquid_cash"]) == 800.0
        # Balance dips to 100 after $700 rent before $3000 payday
        assert float(cal["lowest_projected_balance"]) == 100.0
        assert cal["crunch_days_count"] >= 1
        assert float(cal["ending_projected_balance"]) == 3100.0

        # Mark rent paid -> creates ledger transaction + advances due date by 1 month
        paid_resp = await client.post(
            f"/api/v1/recurring/{rent['id']}/mark-paid", headers=auth_headers
        )
        assert paid_resp.status_code == 200
        paid = paid_resp.json()
        assert paid["transaction_id"] is not None
        assert paid["item"]["next_due_date"] > due_soon


@pytest.mark.asyncio
async def test_feature3_real_portfolio_holdings_live_pnl_and_allocation(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    with (
        patch(
            "app.services.portfolio_service.fetch_multiple_charts",
            new=AsyncMock(side_effect=_mock_charts),
        ),
        patch(
            "app.services.fx_service.fetch_nbg_forex_rates",
            new=AsyncMock(return_value=_mock_nbg_rates()),
        ),
    ):
        h1 = await client.post(
            "/api/v1/wealth/holdings",
            headers=auth_headers,
            json={"symbol": "NVDA", "quantity": "10", "avg_cost": "100.00", "currency": "USD"},
        )
        assert h1.status_code == 201
        hid = h1.json()["id"]

        # Adding more NVDA merges lot using weighted average cost: (10*100 + 10*120)/20 = 110
        h1_more = await client.post(
            "/api/v1/wealth/holdings",
            headers=auth_headers,
            json={"symbol": "NVDA", "quantity": "10", "avg_cost": "120.00", "currency": "USD"},
        )
        assert h1_more.status_code == 201
        assert float(h1_more.json()["quantity"]) == 20.0
        assert float(h1_more.json()["avg_cost"]) == pytest.approx(110.0, rel=1e-3)

        await client.post(
            "/api/v1/wealth/holdings",
            headers=auth_headers,
            json={"symbol": "BTC", "quantity": "0.1", "avg_cost": "80000.00", "currency": "USD"},
        )

        overview = (await client.get("/api/v1/wealth/holdings", headers=auth_headers)).json()
        assert overview["holdings_count"] == 2
        # NVDA: 20 * 140 = 2800 (cost 2200 -> +600), BTC-USD: 0.1 * 92000 = 9200 (cost 8000 -> +1200)
        assert float(overview["total_market_value"]) == pytest.approx(12000.0, rel=1e-2)
        assert float(overview["total_unrealized_pnl"]) == pytest.approx(1800.0, rel=1e-2)
        assert len(overview["allocation"]) == 2

        # Update & delete
        upd = await client.patch(
            f"/api/v1/wealth/holdings/{hid}",
            headers=auth_headers,
            json={"notes": "Core AI holding"},
        )
        assert upd.status_code == 200
        assert upd.json()["notes"] == "Core AI holding"

        del_r = await client.delete(f"/api/v1/wealth/holdings/{hid}", headers=auth_headers)
        assert del_r.status_code == 204


@pytest.mark.asyncio
async def test_feature4_receipt_vault_upload_preview_warranty_and_tx_link(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "Card", "type": "checking", "currency": "USD", "initial_balance": "2000.00"},
        )
    ).json()
    tx = (
        await client.post(
            "/api/v1/transactions",
            headers=auth_headers,
            json={
                "account_id": acc["id"],
                "amount": "1299.00",
                "direction": "outflow",
                "occurred_at": date.today().isoformat(),
                "merchant": "Zoomer Electronics",
            },
        )
    ).json()

    return_deadline = (date.today() + timedelta(days=5)).isoformat()
    warranty_end = (date.today() + timedelta(days=365)).isoformat()

    up = await client.post(
        "/api/v1/vault/upload",
        headers=auth_headers,
        data={
            "merchant_name": "Zoomer Electronics",
            "total_amount": "1299.00",
            "currency": "USD",
            "return_by_date": return_deadline,
            "warranty_expires_at": warranty_end,
            "notes": "MacBook Air warranty receipt",
            "transaction_id": tx["id"],
        },
        files={"file": ("zoomer_receipt.png", b"\x89PNG\r\n\x1a\nFAKEPNGDATA", "image/png")},
    )
    assert up.status_code == 201
    doc = up.json()
    assert doc["merchant_name"] == "Zoomer Electronics"
    assert doc["return_status"] == "expiring_soon"
    assert doc["warranty_status"] == "active"
    assert doc["linked_transactions_count"] == 1

    # List & filter Vault
    vault_list = (
        await client.get("/api/v1/vault/documents?q=MacBook&warranty_only=true", headers=auth_headers)
    ).json()
    assert vault_list["total"] == 1
    assert vault_list["expiring_soon_count"] == 1

    # Preview / download raw bytes
    file_resp = await client.get(f"/api/v1/vault/documents/{doc['id']}/file", headers=auth_headers)
    assert file_resp.status_code == 200
    assert file_resp.content.startswith(b"\x89PNG")

    # Update metadata
    patch_resp = await client.patch(
        f"/api/v1/vault/documents/{doc['id']}",
        headers=auth_headers,
        json={"notes": "Updated warranty note"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["notes"] == "Updated warranty note"

    # Delete from Vault
    del_resp = await client.delete(f"/api/v1/vault/documents/{doc['id']}", headers=auth_headers)
    assert del_resp.status_code == 204


@pytest.mark.asyncio
async def test_feature5_notification_center_alert_evaluation_and_dedupe(
    client: AsyncClient, auth_headers: dict[str, str]
) -> None:
    acc = (
        await client.post(
            "/api/v1/accounts",
            headers=auth_headers,
            json={"name": "Checking", "type": "checking", "currency": "USD", "initial_balance": "1000.00"},
        )
    ).json()

    # Create a bill due tomorrow
    await client.post(
        "/api/v1/recurring",
        headers=auth_headers,
        json={
            "account_id": acc["id"],
            "merchant_name": "MagtiCom Fiber",
            "amount": "45.00",
            "currency": "USD",
            "direction": "outflow",
            "cadence": "monthly",
            "next_due_date": (date.today() + timedelta(days=1)).isoformat(),
        },
    )

    # Create duplicate charges within 24h
    for _ in range(2):
        await client.post(
            "/api/v1/transactions",
            headers=auth_headers,
            json={
                "account_id": acc["id"],
                "amount": "19.99",
                "direction": "outflow",
                "occurred_at": date.today().isoformat(),
                "merchant": "Duplicate SaaS",
            },
        )

    # Add watchlist alert whose buy target is ABOVE mocked live price ($140 <= $150 -> triggers!)
    with patch(
        "app.api.v1.markets.fetch_symbol_chart",
        new=AsyncMock(return_value=_mock_charts(["NVDA"])["NVDA"]),
    ), patch(
        "app.api.v1.markets.fetch_multiple_charts",
        new=AsyncMock(side_effect=_mock_charts),
    ):
        wl = await client.post(
            "/api/v1/markets/watchlist",
            headers=auth_headers,
            json={"symbol": "NVDA", "target_buy_price": "150.00", "alert_enabled": True, "notify_email": True},
        )
        assert wl.status_code == 201

    with patch(
        "app.services.notification_service.fetch_multiple_charts",
        new=AsyncMock(side_effect=_mock_charts),
    ):
        ev1 = (await client.post("/api/v1/notifications/evaluate", headers=auth_headers)).json()
        assert ev1["created_count"] >= 3  # price_alert + bill_due + duplicate_charge anomaly

        # Re-running evaluation is idempotent (deduplicated!)
        ev2 = (await client.post("/api/v1/notifications/evaluate", headers=auth_headers)).json()
        assert ev2["created_count"] == 0

    feed = (await client.get("/api/v1/notifications", headers=auth_headers)).json()
    assert feed["unread_count"] >= 3
    kinds = {n["kind"] for n in feed["items"]}
    assert "price_alert" in kinds
    assert "bill_due" in kinds
    assert "anomaly" in kinds

    # Preferences update
    pref = await client.patch(
        "/api/v1/notifications/preferences",
        headers=auth_headers,
        json={"email_price_alerts": False},
    )
    assert pref.status_code == 200
    assert pref.json()["email_price_alerts"] is False

    # Mark all read
    read_all = await client.post("/api/v1/notifications/read-all", headers=auth_headers)
    assert read_all.status_code == 200
    feed_after = (await client.get("/api/v1/notifications", headers=auth_headers)).json()
    assert feed_after["unread_count"] == 0
