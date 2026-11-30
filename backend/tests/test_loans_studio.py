"""Tests for Ultra-Flexible Bank Loan, Mortgage & Refinancing Studio."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Account
from app.models.planning import RecurringItem
from app.models.user import User


@pytest.mark.asyncio
async def test_bank_loan_studio_simulation_compare_and_activation(
    test_db_session: AsyncSession,
    client: AsyncClient,
    auth_headers: dict[str, str],
) -> None:
    user = await test_db_session.scalar(select(User).where(User.email == "alice@financinio.app"))
    assert user is not None

    # 1. Benchmarks & Georgian Bank Presets
    bench_resp = await client.get("/api/v1/loans/benchmarks", headers=auth_headers)
    assert bench_resp.status_code == 200
    bench = bench_resp.json()
    assert bench["nbg_refinancing_pct"] == 8.25
    assert len(bench["presets"]) >= 7

    # 2. Ultra-Flexible Simulation: Hybrid Step-Rate + Grace Period + Fees + Extra Monthly + Lump Sum
    sim_payload = {
        "name": "BOG Tbilisi Apartment",
        "lender_name": "Bank of Georgia",
        "loan_type": "mortgage",
        "currency": "GEL",
        "principal": 200000,
        "down_payment": 50000,
        "term_months": 180,
        "repayment_method": "annuity",
        "rate_type": "hybrid",
        "nominal_rate_pct": 11.5,
        "index_name": "nbg_refi",
        "index_rate_pct": 8.25,
        "spread_pct": 3.5,
        "hybrid_fixed_months": 36,
        "hybrid_followup_rate_pct": 12.25,
        "origination_fee_pct": 0.5,
        "notary_appraisal_fee": 450,
        "monthly_insurance_pct": 0.035,
        "early_repayment_fee_pct": 2.0,
        "grace_months": 3,
        "grace_mode": "interest_only",
        "start_date": date.today().isoformat(),
        "extra_monthly_payment": 300,
        "extra_payment_strategy": "shorten_term",
        "lump_sum_payments": [{"month": 12, "amount": 15000, "label": "Annual Bonus"}],
    }
    sim_resp = await client.post("/api/v1/loans/simulate", headers=auth_headers, json=sim_payload)
    assert sim_resp.status_code == 200, sim_resp.text
    sim = sim_resp.json()

    # Effective APR must reflect origination + notary + insurance + compounding (higher than 11.5%)
    assert sim["effective_apr_pct"] > sim["nominal_rate_pct"]
    assert sim["early_payoff_impact"]["has_extras"] is True
    assert sim["early_payoff_impact"]["interest_saved"] > 10000
    assert sim["early_payoff_impact"]["months_saved"] >= 12
    assert len(sim["stress_tests"]["rate_shocks"]) == 4
    assert sim["affordability"] is not None
    assert len(sim["schedule"]) == sim["actual_months"]
    assert sim["schedule"][-1]["remaining_balance"] == 0.0

    # 3. Differentiated USD Loan with FX Shock Stress Tests
    diff_resp = await client.post(
        "/api/v1/loans/simulate",
        headers=auth_headers,
        json={
            "currency": "USD",
            "principal": 80000,
            "term_months": 120,
            "repayment_method": "differentiated",
            "rate_type": "floating",
            "index_name": "sofr",
            "index_rate_pct": 3.95,
            "spread_pct": 4.5,
        },
    )
    assert diff_resp.status_code == 200
    diff_sim = diff_resp.json()
    assert diff_sim["max_monthly_payment"] > diff_sim["min_monthly_payment"]
    assert len(diff_sim["stress_tests"]["fx_shocks"]) == 3

    # 4. Side-by-Side Multi-Offer Comparator
    cmp_resp = await client.post(
        "/api/v1/loans/compare",
        headers=auth_headers,
        json={
            "offers": [
                {
                    "name": "BOG GEL Floating",
                    "lender_name": "BOG",
                    "currency": "GEL",
                    "principal": 200000,
                    "term_months": 180,
                    "rate_type": "floating",
                    "index_name": "nbg_refi",
                    "index_rate_pct": 8.25,
                    "spread_pct": 3.25,
                },
                {
                    "name": "TBC GEL Fixed",
                    "lender_name": "TBC",
                    "currency": "GEL",
                    "principal": 200000,
                    "term_months": 180,
                    "rate_type": "fixed",
                    "nominal_rate_pct": 12.5,
                },
            ]
        },
    )
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    assert len(cmp_data["offers"]) == 2
    assert cmp_data["winners"]["lowest_total_cost"] == 1

    # 5. CSV Amortization Export
    csv_resp = await client.post("/api/v1/loans/export-csv", headers=auth_headers, json=sim_payload)
    assert csv_resp.status_code == 200
    assert "Remaining Balance" in csv_resp.text

    # 6. Activate & Track Loan -> Auto-Creates Loan Liability Account + Recurring Calendar Bill
    save_resp = await client.post(
        "/api/v1/loans",
        headers=auth_headers,
        json={**sim_payload, "activate_in_ledger": True, "notes": "Approved offer"},
    )
    assert save_resp.status_code == 201, save_resp.text
    saved = save_resp.json()
    assert saved["account_id"] is not None
    assert saved["recurring_item_id"] is not None
    assert saved["status"] == "active"

    # Verify liability account and recurring bill actually exist in DB
    acc = await test_db_session.scalar(select(Account).where(Account.user_id == user.id, Account.type == "loan"))
    assert acc is not None
    assert acc.current_balance == Decimal("-200000.00")

    rec = await test_db_session.scalar(select(RecurringItem).where(RecurringItem.user_id == user.id))
    assert rec is not None
    assert rec.direction == "outflow"

    # 7. Record Extra Principal Payment -> updates both TrackedLoan & Liability Account
    extra_resp = await client.post(
        f"/api/v1/loans/{saved['id']}/extra-payment",
        headers=auth_headers,
        json={"amount": "25000.00", "note": "Q4 Bonus Prepayment"},
    )
    assert extra_resp.status_code == 200
    assert extra_resp.json()["remaining_balance"] == "175000.00"
    assert extra_resp.json()["paid_progress_pct"] == 12.5
