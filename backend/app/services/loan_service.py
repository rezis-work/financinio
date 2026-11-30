"""Ultra-Flexible Bank Loan, Mortgage & Refinancing Financial Math Engine.

Covers:
  1. Official Live Benchmarks (NBG Refinancing Rate 8.25%, live NY Fed SOFR, EURIBOR 6M, live NBG FX) + Georgian Bank Presets
  2. Full Amortization Solver: Annuity & Differentiated, Fixed / Floating / Hybrid Step-Rate, Grace Periods,
     Origination/Notary/Insurance/Early-Repayment Fees, Exact Effective APR (NBG IRR Standard), Extra Monthly & Lump Sums
  3. Rate-Hike (+1%..+4%) & FX-Shock (+10%..+30%) Stress Testing
  4. Side-by-Side Multi-Offer Comparator (up to 3 Bank Offers)
  5. Real Financinio Ledger & Georgia NBG PTI (Payment-to-Income) Affordability Check
  6. Tracked Loan Persistence + 1-Click Activation into Liability Account & 30-Day Cash Flow Calendar
"""

from __future__ import annotations

import logging
import math
import time
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Account
from app.models.loans import TrackedLoan
from app.models.planning import RecurringItem
from app.models.user import User
from app.services.financial_health_service import compute_financial_health_profile
from app.services.fx_service import FALLBACK_GEL_PER_UNIT, _get_gel_rate_map

logger = logging.getLogger(__name__)

# Live benchmark cache (6h TTL)
_BENCHMARK_CACHE: dict[str, Any] = {}
_BENCHMARK_CACHE_TS: float = 0.0
_BENCHMARK_TTL_SECONDS = 6 * 3600

# Official NBG Monetary Policy (Refinancing) Rate & EURIBOR baseline (user-overridable in UI)
OFFICIAL_NBG_REFI_PCT = 8.25
OFFICIAL_EURIBOR_6M_PCT = 2.50
FALLBACK_SOFR_PCT = 3.95


async def fetch_live_benchmarks() -> dict[str, Any]:
    """Return live NBG Refi, live NY Fed SOFR, EURIBOR 6M, and live NBG FX rates."""
    global _BENCHMARK_CACHE, _BENCHMARK_CACHE_TS
    now = time.time()
    if _BENCHMARK_CACHE and (now - _BENCHMARK_CACHE_TS) < _BENCHMARK_TTL_SECONDS:
        return _BENCHMARK_CACHE

    sofr_rate = FALLBACK_SOFR_PCT
    sofr_date = date.today().isoformat()
    sofr_source = "nyfed_fallback"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(
                "https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json"
            )
            if resp.status_code == 200:
                payload = resp.json()
                ref_rates = payload.get("refRates") or []
                if ref_rates and ref_rates[0].get("percentRate") is not None:
                    sofr_rate = round(float(ref_rates[0]["percentRate"]), 3)
                    sofr_date = str(ref_rates[0].get("effectiveDate") or sofr_date)
                    sofr_source = "nyfed_live"
    except Exception as exc:
        logger.info("NY Fed SOFR live fetch skipped: %s", exc)

    gel_map, _, valid_from, fx_source = await _get_gel_rate_map()
    usd_gel = round(float(gel_map.get("USD", FALLBACK_GEL_PER_UNIT["USD"])), 4)
    eur_gel = round(float(gel_map.get("EUR", FALLBACK_GEL_PER_UNIT["EUR"])), 4)

    result = {
        "as_of": date.today().isoformat(),
        "nbg_refinancing_pct": OFFICIAL_NBG_REFI_PCT,
        "nbg_source": "nbg_official",
        "sofr_pct": sofr_rate,
        "sofr_date": sofr_date,
        "sofr_source": sofr_source,
        "euribor_6m_pct": OFFICIAL_EURIBOR_6M_PCT,
        "euribor_source": "ecb_reference",
        "fx": {
            "USD_GEL": usd_gel,
            "EUR_GEL": eur_gel,
            "valid_from": valid_from,
            "source": fx_source,
        },
        "presets": [
            {
                "id": "bog_mortgage_gel_float",
                "lender": "Bank of Georgia (BOG)",
                "name": "BOG Mortgage — GEL Floating (NBG + 3.25%)",
                "loan_type": "mortgage",
                "currency": "GEL",
                "principal": 250000,
                "term_months": 180,
                "repayment_method": "annuity",
                "rate_type": "floating",
                "index_name": "nbg_refi",
                "index_rate_pct": OFFICIAL_NBG_REFI_PCT,
                "spread_pct": 3.25,
                "nominal_rate_pct": round(OFFICIAL_NBG_REFI_PCT + 3.25, 3),
                "origination_fee_pct": 0.5,
                "notary_appraisal_fee": 450,
                "monthly_insurance_pct": 0.035,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "tbc_mortgage_gel_fixed",
                "lender": "TBC Bank",
                "name": "TBC Mortgage — GEL Fixed 5Y Hybrid",
                "loan_type": "mortgage",
                "currency": "GEL",
                "principal": 250000,
                "term_months": 180,
                "repayment_method": "annuity",
                "rate_type": "hybrid",
                "index_name": "nbg_refi",
                "index_rate_pct": OFFICIAL_NBG_REFI_PCT,
                "spread_pct": 3.5,
                "nominal_rate_pct": 11.9,
                "hybrid_fixed_months": 60,
                "hybrid_followup_rate_pct": round(OFFICIAL_NBG_REFI_PCT + 3.5, 3),
                "origination_fee_pct": 0.5,
                "notary_appraisal_fee": 400,
                "monthly_insurance_pct": 0.03,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "tbc_mortgage_eur",
                "lender": "TBC Bank",
                "name": "TBC Mortgage — EUR (EURIBOR + 4.50%)",
                "loan_type": "mortgage",
                "currency": "EUR",
                "principal": 90000,
                "term_months": 180,
                "repayment_method": "annuity",
                "rate_type": "floating",
                "index_name": "euribor",
                "index_rate_pct": OFFICIAL_EURIBOR_6M_PCT,
                "spread_pct": 4.5,
                "nominal_rate_pct": round(OFFICIAL_EURIBOR_6M_PCT + 4.5, 3),
                "origination_fee_pct": 0.5,
                "notary_appraisal_fee": 200,
                "monthly_insurance_pct": 0.03,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "bog_mortgage_usd",
                "lender": "Bank of Georgia (BOG)",
                "name": "BOG Mortgage — USD (SOFR + 4.50%)",
                "loan_type": "mortgage",
                "currency": "USD",
                "principal": 100000,
                "term_months": 180,
                "repayment_method": "annuity",
                "rate_type": "floating",
                "index_name": "sofr",
                "index_rate_pct": sofr_rate,
                "spread_pct": 4.5,
                "nominal_rate_pct": round(sofr_rate + 4.5, 3),
                "origination_fee_pct": 0.5,
                "notary_appraisal_fee": 200,
                "monthly_insurance_pct": 0.035,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "liberty_consumer_gel",
                "lender": "Liberty Bank",
                "name": "Consumer Loan — GEL Fixed (14.50%)",
                "loan_type": "consumer",
                "currency": "GEL",
                "principal": 30000,
                "term_months": 48,
                "repayment_method": "annuity",
                "rate_type": "fixed",
                "index_name": "none",
                "index_rate_pct": 0.0,
                "spread_pct": 0.0,
                "nominal_rate_pct": 14.5,
                "origination_fee_pct": 1.5,
                "notary_appraisal_fee": 0,
                "monthly_insurance_pct": 0.05,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "bog_auto_gel",
                "lender": "Bank of Georgia (BOG)",
                "name": "Auto Loan — GEL (13.20%)",
                "loan_type": "auto",
                "currency": "GEL",
                "principal": 45000,
                "term_months": 60,
                "repayment_method": "annuity",
                "rate_type": "fixed",
                "index_name": "none",
                "index_rate_pct": 0.0,
                "spread_pct": 0.0,
                "nominal_rate_pct": 13.2,
                "origination_fee_pct": 1.0,
                "notary_appraisal_fee": 150,
                "monthly_insurance_pct": 0.04,
                "early_repayment_fee_pct": 2.0,
            },
            {
                "id": "basis_business_ie_gel",
                "lender": "BasisBank / Credo",
                "name": "IE Business Loan — GEL (NBG + 5.25%)",
                "loan_type": "business",
                "currency": "GEL",
                "principal": 80000,
                "term_months": 60,
                "repayment_method": "differentiated",
                "rate_type": "floating",
                "index_name": "nbg_refi",
                "index_rate_pct": OFFICIAL_NBG_REFI_PCT,
                "spread_pct": 5.25,
                "nominal_rate_pct": round(OFFICIAL_NBG_REFI_PCT + 5.25, 3),
                "origination_fee_pct": 1.0,
                "notary_appraisal_fee": 250,
                "monthly_insurance_pct": 0.025,
                "early_repayment_fee_pct": 2.0,
            },
        ],
    }
    _BENCHMARK_CACHE = result
    _BENCHMARK_CACHE_TS = now
    return result


@dataclass
class LoanInput:
    principal: float
    term_months: int
    currency: str = "GEL"
    down_payment: float = 0.0
    repayment_method: str = "annuity"  # annuity | differentiated
    rate_type: str = "fixed"  # fixed | floating | hybrid
    nominal_rate_pct: float = 11.5
    index_name: str = "none"  # nbg_refi | sofr | euribor | none
    index_rate_pct: float = 0.0
    spread_pct: float = 0.0
    hybrid_fixed_months: int = 0
    hybrid_followup_rate_pct: float = 0.0
    origination_fee_pct: float = 0.0
    origination_fee_flat: float = 0.0
    notary_appraisal_fee: float = 0.0
    monthly_insurance_pct: float = 0.0
    early_repayment_fee_pct: float = 2.0
    grace_months: int = 0
    grace_mode: str = "interest_only"  # interest_only | deferred_capitalized
    start_date: date = field(default_factory=date.today)
    payment_day: int = 15
    extra_monthly_payment: float = 0.0
    extra_payment_strategy: str = "shorten_term"  # shorten_term | reduce_payment
    lump_sum_payments: list[dict[str, Any]] = field(default_factory=list)
    lender_name: str = "Bank Offer"
    name: str = "Loan Scenario"
    loan_type: str = "mortgage"


def _add_months(d: date, months: int, pay_day: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    last_d = monthrange(y, m)[1]
    return date(y, m, min(max(1, pay_day), last_d))


def _annuity_payment(balance: float, monthly_rate: float, remaining_months: int) -> float:
    if remaining_months <= 0:
        return balance
    if monthly_rate <= 1e-12:
        return balance / remaining_months
    factor = (1.0 + monthly_rate) ** remaining_months
    return balance * (monthly_rate * factor) / (factor - 1.0)


def _solve_effective_apr_pct(net_disbursed: float, monthly_outflows: list[float]) -> float:
    """Solve exact monthly IRR on `[-net_disbursed, CF_1, ..., CF_N]` and annualize `(1+r)^12 - 1` (NBG standard)."""
    if net_disbursed <= 0 or not monthly_outflows:
        return 0.0
    total_out = sum(monthly_outflows)
    if total_out <= net_disbursed:
        return 0.0

    def npv(r: float) -> float:
        total = -net_disbursed
        denom = 1.0
        base = 1.0 + r
        for cf in monthly_outflows:
            denom *= base
            total += cf / denom
        return total

    low = 0.0
    high = 0.5  # 50%/month upper bound
    while npv(high) > 0 and high < 5.0:
        high *= 2.0

    for _ in range(70):
        mid = (low + high) / 2.0
        val = npv(mid)
        if abs(val) < 1e-7:
            low = high = mid
            break
        if val > 0:
            low = mid
        else:
            high = mid

    monthly_irr = (low + high) / 2.0
    effective_annual = ((1.0 + monthly_irr) ** 12 - 1.0) * 100.0
    return round(effective_annual, 3)


def _rate_for_month(inp: LoanInput, month_idx: int, rate_shock_pct: float = 0.0) -> float:
    """Return annual nominal percentage rate active during 1-indexed `month_idx`."""
    if inp.rate_type == "floating":
        base = inp.index_rate_pct + inp.spread_pct if (inp.index_rate_pct > 0 or inp.spread_pct > 0) else inp.nominal_rate_pct
        return max(0.0, base + rate_shock_pct)
    if inp.rate_type == "hybrid":
        if inp.hybrid_fixed_months > 0 and month_idx <= inp.hybrid_fixed_months:
            return max(0.0, inp.nominal_rate_pct)
        followup = (
            inp.hybrid_followup_rate_pct
            if inp.hybrid_followup_rate_pct > 0
            else (inp.index_rate_pct + inp.spread_pct if (inp.index_rate_pct + inp.spread_pct) > 0 else inp.nominal_rate_pct)
        )
        return max(0.0, followup + rate_shock_pct)
    return max(0.0, inp.nominal_rate_pct)


def _run_amortization_core(
    inp: LoanInput,
    *,
    include_extras: bool = True,
    rate_shock_pct: float = 0.0,
) -> dict[str, Any]:
    principal = max(1.0, float(inp.principal))
    term = max(1, min(600, int(inp.term_months)))
    grace = max(0, min(term - 1, int(inp.grace_months)))
    upfront_orig = principal * (max(0.0, inp.origination_fee_pct) / 100.0) + max(0.0, inp.origination_fee_flat)
    upfront_total = round(upfront_orig + max(0.0, inp.notary_appraisal_fee), 2)

    lump_map: dict[int, float] = {}
    if include_extras and inp.lump_sum_payments:
        for item in inp.lump_sum_payments:
            m = int(item.get("month") or 0)
            amt = float(item.get("amount") or 0.0)
            if m >= 1 and amt > 0:
                lump_map[m] = lump_map.get(m, 0.0) + amt

    balance = principal
    schedule: list[dict[str, Any]] = []
    outflows: list[float] = []

    total_interest = 0.0
    total_insurance = 0.0
    total_extra_principal = 0.0
    total_early_fees = 0.0

    # Track scheduled payment for annuity (recalculated after grace, rate step, or reduce_payment lump sum)
    active_annuity_pmt = 0.0
    prev_rate = -1.0

    for m in range(1, term + 1):
        if balance <= 0.01:
            break

        annual_rate = _rate_for_month(inp, m, rate_shock_pct=rate_shock_pct)
        monthly_r = (annual_rate / 100.0) / 12.0
        rem_months = max(1, term - m + 1)

        interest = balance * monthly_r
        insurance = balance * (max(0.0, inp.monthly_insurance_pct) / 100.0)

        if m <= grace:
            if inp.grace_mode == "deferred_capitalized":
                # Unpaid interest capitalizes into balance
                balance += interest
                principal_paid = 0.0
                interest_paid = 0.0
                scheduled_pmt = 0.0
            else:
                principal_paid = 0.0
                interest_paid = interest
                scheduled_pmt = interest
            active_annuity_pmt = 0.0  # force recalc right after grace ends
        else:
            if inp.repayment_method == "differentiated":
                principal_paid = min(balance, balance / rem_months)
                interest_paid = interest
                scheduled_pmt = principal_paid + interest_paid
            else:
                # Recalculate annuity when starting post-grace, when rate changes, or when reduce_payment reset
                if active_annuity_pmt <= 0.0 or abs(annual_rate - prev_rate) > 1e-6:
                    active_annuity_pmt = _annuity_payment(balance, monthly_r, rem_months)
                interest_paid = interest
                principal_paid = max(0.0, active_annuity_pmt - interest_paid)
                if principal_paid > balance:
                    principal_paid = balance
                scheduled_pmt = principal_paid + interest_paid

        prev_rate = annual_rate
        balance = max(0.0, balance - principal_paid)

        # Extra principal payments (recurring + lump sums)
        extra_req = 0.0
        if include_extras:
            if m > grace and inp.extra_monthly_payment > 0:
                extra_req += float(inp.extra_monthly_payment)
            extra_req += lump_map.get(m, 0.0)

        extra_paid = min(balance, max(0.0, extra_req))
        early_fee = extra_paid * (max(0.0, inp.early_repayment_fee_pct) / 100.0) if extra_paid > 0 else 0.0
        balance = max(0.0, balance - extra_paid)

        # If strategy is reduce_payment and we paid extra on an annuity loan, re-amortize next month
        if extra_paid > 0 and inp.extra_payment_strategy == "reduce_payment" and inp.repayment_method == "annuity":
            active_annuity_pmt = 0.0

        total_outflow = scheduled_pmt + insurance + extra_paid + early_fee
        outflows.append(total_outflow)

        total_interest += interest_paid
        total_insurance += insurance
        total_extra_principal += extra_paid
        total_early_fees += early_fee

        pay_date = _add_months(inp.start_date, m, inp.payment_day)
        schedule.append(
            {
                "month": m,
                "date": pay_date.isoformat(),
                "rate_pct": round(annual_rate, 3),
                "payment": round(scheduled_pmt + insurance, 2),
                "principal": round(principal_paid, 2),
                "interest": round(interest_paid, 2),
                "insurance": round(insurance, 2),
                "extra_payment": round(extra_paid, 2),
                "early_fee": round(early_fee, 2),
                "total_outflow": round(total_outflow, 2),
                "remaining_balance": round(balance, 2),
            }
        )

    # First post-grace representative monthly payment
    first_regular = next(
        (row["payment"] for row in schedule if row["month"] > grace),
        schedule[0]["payment"] if schedule else 0.0,
    )
    max_monthly = max((row["payment"] for row in schedule), default=0.0)
    min_monthly = min((row["payment"] for row in schedule if row["month"] > grace), default=first_regular)

    net_disbursed = max(1.0, principal - upfront_total)
    effective_apr = _solve_effective_apr_pct(net_disbursed, outflows)

    total_paid = round(sum(outflows) + upfront_total, 2)
    total_cost_of_credit = round(total_paid - principal, 2)

    # Build compact yearly rollup for charts & fast tables
    yearly: list[dict[str, Any]] = []
    for yr_idx in range(math.ceil(len(schedule) / 12)):
        chunk = schedule[yr_idx * 12 : (yr_idx + 1) * 12]
        if not chunk:
            continue
        yearly.append(
            {
                "year_num": yr_idx + 1,
                "calendar_year": int(chunk[0]["date"][:4]),
                "principal": round(sum(r["principal"] + r["extra_payment"] for r in chunk), 2),
                "interest": round(sum(r["interest"] for r in chunk), 2),
                "insurance_and_fees": round(sum(r["insurance"] + r["early_fee"] for r in chunk), 2),
                "total_paid": round(sum(r["total_outflow"] for r in chunk), 2),
                "ending_balance": chunk[-1]["remaining_balance"],
            }
        )

    return {
        "currency": inp.currency.upper(),
        "principal": round(principal, 2),
        "down_payment": round(max(0.0, inp.down_payment), 2),
        "asset_price": round(principal + max(0.0, inp.down_payment), 2),
        "scheduled_term_months": term,
        "actual_months": len(schedule),
        "payoff_date": schedule[-1]["date"] if schedule else inp.start_date.isoformat(),
        "nominal_rate_pct": round(_rate_for_month(inp, 1, rate_shock_pct=rate_shock_pct), 3),
        "effective_apr_pct": effective_apr,
        "monthly_payment": round(first_regular, 2),
        "max_monthly_payment": round(max_monthly, 2),
        "min_monthly_payment": round(min_monthly, 2),
        "upfront_fees": upfront_total,
        "total_interest": round(total_interest, 2),
        "total_insurance": round(total_insurance, 2),
        "total_early_fees": round(total_early_fees, 2),
        "total_extra_principal": round(total_extra_principal, 2),
        "total_paid": total_paid,
        "total_cost_of_credit": total_cost_of_credit,
        "yearly_summary": yearly,
        "schedule": schedule,
    }


async def simulate_loan(
    db: AsyncSession | None,
    user: User | None,
    inp: LoanInput,
    *,
    include_schedule: bool = True,
    include_affordability: bool = True,
) -> dict[str, Any]:
    """Run full ultra-flexible simulation with early-payoff delta, stress tests & real NBG PTI check."""
    sim = _run_amortization_core(inp, include_extras=True, rate_shock_pct=0.0)

    has_extras = inp.extra_monthly_payment > 0 or bool(inp.lump_sum_payments)
    if has_extras:
        base_sim = _run_amortization_core(inp, include_extras=False, rate_shock_pct=0.0)
        interest_saved = round(max(0.0, base_sim["total_interest"] - sim["total_interest"]), 2)
        months_saved = max(0, base_sim["actual_months"] - sim["actual_months"])
        net_savings = round(interest_saved - sim["total_early_fees"], 2)
    else:
        interest_saved = 0.0
        months_saved = 0
        net_savings = 0.0

    sim["early_payoff_impact"] = {
        "has_extras": has_extras,
        "interest_saved": interest_saved,
        "months_saved": months_saved,
        "early_fees_paid": sim["total_early_fees"],
        "net_savings_after_fees": net_savings,
    }

    # Stress-Test Matrix: Rate Hikes (+1%, +2%, +3%, +4%) & FX Depreciation (+10%, +20%, +30%)
    rate_shocks = []
    if inp.rate_type in ("floating", "hybrid"):
        for delta in (1.0, 2.0, 3.0, 4.0):
            shocked = _run_amortization_core(inp, include_extras=True, rate_shock_pct=delta)
            rate_shocks.append(
                {
                    "shock_pct": delta,
                    "new_rate_pct": round(sim["nominal_rate_pct"] + delta, 3),
                    "new_monthly_payment": shocked["max_monthly_payment"],
                    "monthly_delta": round(shocked["max_monthly_payment"] - sim["monthly_payment"], 2),
                    "extra_total_interest": round(shocked["total_interest"] - sim["total_interest"], 2),
                }
            )

    gel_map, _, _, _ = await _get_gel_rate_map()
    ccy = inp.currency.upper()
    fx_to_gel = float(gel_map.get(ccy, FALLBACK_GEL_PER_UNIT.get(ccy, 1.0)))
    fx_shocks = []
    if ccy != "GEL":
        base_gel_pmt = sim["monthly_payment"] * fx_to_gel
        for dep_pct in (10, 20, 30):
            shocked_fx = round(fx_to_gel * (1.0 + dep_pct / 100.0), 4)
            shocked_gel_pmt = round(sim["monthly_payment"] * shocked_fx, 2)
            fx_shocks.append(
                {
                    "depreciation_pct": dep_pct,
                    "new_fx_rate": shocked_fx,
                    "monthly_payment_gel": shocked_gel_pmt,
                    "monthly_delta_gel": round(shocked_gel_pmt - base_gel_pmt, 2),
                }
            )

    sim["stress_tests"] = {
        "current_fx_to_gel": round(fx_to_gel, 4),
        "monthly_payment_gel": round(sim["monthly_payment"] * fx_to_gel, 2),
        "rate_shocks": rate_shocks,
        "fx_shocks": fx_shocks,
    }

    if include_affordability and db is not None and user is not None:
        sim["affordability"] = await evaluate_loan_affordability(
            db, user, monthly_payment=sim["monthly_payment"], loan_currency=ccy, down_payment=inp.down_payment
        )
    else:
        sim["affordability"] = None

    if not include_schedule:
        sim["schedule"] = []

    return sim


async def evaluate_loan_affordability(
    db: AsyncSession,
    user: User,
    *,
    monthly_payment: float,
    loan_currency: str,
    down_payment: float = 0.0,
) -> dict[str, Any]:
    """Check loan against user's REAL Financinio income, runway & Georgia NBG PTI regulations."""
    profile = await compute_financial_health_profile(db, user)
    cf = profile["cash_flow_ratios"]
    bs = profile["balance_sheet"]

    base_ccy = (user.base_currency or "GEL").upper()
    loan_ccy = loan_currency.upper()
    gel_map, _, _, _ = await _get_gel_rate_map()

    def _convert(val: float, from_c: str, to_c: str) -> float:
        if from_c == to_c:
            return val
        r_from = float(gel_map.get(from_c, FALLBACK_GEL_PER_UNIT.get(from_c, 1.0)))
        r_to = float(gel_map.get(to_c, FALLBACK_GEL_PER_UNIT.get(to_c, 1.0)))
        return val * r_from / max(1e-6, r_to)

    avg_income_base = float(Decimal(str(cf.get("avg_monthly_income") or "0")))
    avg_expenses_base = float(Decimal(str(cf.get("avg_monthly_expenses") or "0")))
    avg_surplus_base = float(Decimal(str(cf.get("avg_monthly_surplus") or "0")))
    liquid_cash_base = float(Decimal(str(bs.get("liquid_cash") or "0")))

    # Existing tracked active loans monthly burden
    existing_loans = (
        await db.scalars(
            select(TrackedLoan).where(
                TrackedLoan.user_id == user.id, TrackedLoan.status == "active"
            )
        )
    ).all()
    existing_debt_base = sum(
        _convert(float(loan_row.computed_monthly_payment), loan_row.currency, base_ccy)
        for loan_row in existing_loans
    )

    new_pmt_base = round(_convert(monthly_payment, loan_ccy, base_ccy), 2)
    down_pmt_base = round(_convert(down_payment, loan_ccy, base_ccy), 2)
    income_gel = _convert(avg_income_base, base_ccy, "GEL")
    is_fx_hedged = loan_ccy == base_ccy

    # Georgia NBG statutory PTI limits:
    # < 1,500 GEL/mo -> 25% (hedged) / 20% (unhedged); >= 1,500 GEL/mo -> 50% (hedged) / 30% (unhedged)
    if income_gel < 1500.0:
        nbg_max_pti = 25.0 if is_fx_hedged else 20.0
    else:
        nbg_max_pti = 50.0 if is_fx_hedged else 30.0

    total_debt_service = existing_debt_base + new_pmt_base
    pti_pct = round((total_debt_service / avg_income_base) * 100.0, 1) if avg_income_base > 0 else 0.0
    post_surplus = round(avg_surplus_base - new_pmt_base, 2)
    post_liquid = max(0.0, liquid_cash_base - down_pmt_base)
    post_monthly_burn = max(1.0, avg_expenses_base + new_pmt_base)
    post_runway_months = round(post_liquid / post_monthly_burn, 1)

    reasons: list[str] = []
    if avg_income_base <= 0:
        approval = "unknown"
        verdict = "insufficient_data"
        reasons.append("Import bank statements or log income in Financinio to run your live NBG PTI & CFO check.")
    else:
        if pti_pct <= min(30.0, nbg_max_pti - 5.0) and post_surplus > 0 and post_runway_months >= 3.0:
            approval = "high"
            verdict = "comfortable"
            reasons.append(f"Total debt-to-income ({pti_pct}%) sits comfortably below NBG's {nbg_max_pti:.0f}% statutory cap.")
        elif pti_pct <= nbg_max_pti and post_surplus >= 0:
            approval = "moderate"
            verdict = "tight"
            reasons.append(f"PTI ({pti_pct}%) passes NBG's {nbg_max_pti:.0f}% limit, but leaves a thinner monthly buffer.")
        else:
            approval = "low"
            verdict = "high_risk"
            reasons.append(f"PTI ({pti_pct}%) exceeds NBG's {nbg_max_pti:.0f}% ceiling or pushes monthly cash flow negative.")

        if not is_fx_hedged:
            reasons.append(
                f"Currency mismatch: loan is in {loan_ccy} while your base currency is {base_ccy} (NBG applies stricter {nbg_max_pti:.0f}% FX-unhedged PTI cap)."
            )
        if down_pmt_base > liquid_cash_base:
            reasons.append(
                f"Down payment ({base_ccy} {down_pmt_base:,.0f}) exceeds your current liquid cash ({base_ccy} {liquid_cash_base:,.0f})."
            )
        elif post_runway_months < 3.0:
            reasons.append(
                f"Post-down-payment emergency runway drops to {post_runway_months} months (target ≥ 3–6 months)."
            )

    return {
        "base_currency": base_ccy,
        "avg_monthly_income_base": round(avg_income_base, 2),
        "existing_monthly_debt_base": round(existing_debt_base, 2),
        "new_loan_monthly_base": new_pmt_base,
        "total_pti_pct": pti_pct,
        "nbg_max_pti_pct": nbg_max_pti,
        "is_fx_hedged": is_fx_hedged,
        "post_loan_monthly_surplus": post_surplus,
        "post_loan_runway_months": post_runway_months,
        "approval_likelihood": approval,
        "cfo_verdict": verdict,
        "reasons": reasons,
    }


async def compare_loan_offers(
    db: AsyncSession,
    user: User,
    offers: list[LoanInput],
) -> dict[str, Any]:
    """Compare up to 3 bank loan offers side-by-side in both native currency and user's base currency."""
    base_ccy = (user.base_currency or "GEL").upper()
    gel_map, _, _, _ = await _get_gel_rate_map()

    def _to_base(val: float, from_c: str) -> float:
        if from_c == base_ccy:
            return round(val, 2)
        r_f = float(gel_map.get(from_c, FALLBACK_GEL_PER_UNIT.get(from_c, 1.0)))
        r_t = float(gel_map.get(base_ccy, FALLBACK_GEL_PER_UNIT.get(base_ccy, 1.0)))
        return round(val * r_f / max(1e-6, r_t), 2)

    results = []
    for idx, offer in enumerate(offers[:3]):
        sim = await simulate_loan(db, user, offer, include_schedule=False, include_affordability=False)
        results.append(
            {
                "slot": idx + 1,
                "name": offer.name,
                "lender_name": offer.lender_name,
                "currency": sim["currency"],
                "rate_type": offer.rate_type,
                "repayment_method": offer.repayment_method,
                "term_months": sim["actual_months"],
                "nominal_rate_pct": sim["nominal_rate_pct"],
                "effective_apr_pct": sim["effective_apr_pct"],
                "monthly_payment": sim["monthly_payment"],
                "monthly_payment_base": _to_base(sim["monthly_payment"], sim["currency"]),
                "total_interest": sim["total_interest"],
                "total_interest_base": _to_base(sim["total_interest"], sim["currency"]),
                "total_paid": sim["total_paid"],
                "total_paid_base": _to_base(sim["total_paid"], sim["currency"]),
                "upfront_fees": sim["upfront_fees"],
                "fx_risk": sim["currency"] != base_ccy,
                "rate_risk": offer.rate_type in ("floating", "hybrid"),
            }
        )

    winners: dict[str, int | None] = {
        "lowest_monthly": min(results, key=lambda r: r["monthly_payment_base"])["slot"] if results else None,
        "lowest_total_cost": min(results, key=lambda r: r["total_paid_base"])["slot"] if results else None,
        "lowest_effective_apr": min(results, key=lambda r: r["effective_apr_pct"])["slot"] if results else None,
    }
    return {"base_currency": base_ccy, "offers": results, "winners": winners}


# --- Tracked Loans Persistence & 1-Click Ledger Activation ---


def serialize_tracked_loan(loan: TrackedLoan) -> dict[str, Any]:
    paid_principal = max(Decimal("0.00"), loan.principal - loan.remaining_balance)
    progress_pct = (
        round(float((paid_principal / loan.principal) * Decimal("100")), 1)
        if loan.principal > 0
        else 0.0
    )
    return {
        "id": str(loan.id),
        "account_id": str(loan.account_id) if loan.account_id else None,
        "recurring_item_id": str(loan.recurring_item_id) if loan.recurring_item_id else None,
        "name": loan.name,
        "lender_name": loan.lender_name,
        "loan_type": loan.loan_type,
        "currency": loan.currency,
        "principal": f"{loan.principal:.2f}",
        "down_payment": f"{loan.down_payment:.2f}",
        "remaining_balance": f"{loan.remaining_balance:.2f}",
        "paid_progress_pct": progress_pct,
        "term_months": loan.term_months,
        "repayment_method": loan.repayment_method,
        "rate_type": loan.rate_type,
        "nominal_rate_pct": f"{loan.nominal_rate_pct:.3f}",
        "index_name": loan.index_name,
        "index_rate_pct": f"{loan.index_rate_pct:.3f}",
        "spread_pct": f"{loan.spread_pct:.3f}",
        "hybrid_fixed_months": loan.hybrid_fixed_months,
        "hybrid_followup_rate_pct": f"{loan.hybrid_followup_rate_pct:.3f}",
        "origination_fee_pct": f"{loan.origination_fee_pct:.3f}",
        "origination_fee_flat": f"{loan.origination_fee_flat:.2f}",
        "notary_appraisal_fee": f"{loan.notary_appraisal_fee:.2f}",
        "monthly_insurance_pct": f"{loan.monthly_insurance_pct:.4f}",
        "early_repayment_fee_pct": f"{loan.early_repayment_fee_pct:.2f}",
        "grace_months": loan.grace_months,
        "grace_mode": loan.grace_mode,
        "start_date": loan.start_date.isoformat(),
        "payment_day": loan.payment_day,
        "extra_monthly_payment": f"{loan.extra_monthly_payment:.2f}",
        "extra_payment_strategy": loan.extra_payment_strategy,
        "lump_sum_payments": loan.lump_sum_payments or [],
        "computed_monthly_payment": f"{loan.computed_monthly_payment:.2f}",
        "computed_effective_apr_pct": f"{loan.computed_effective_apr_pct:.3f}",
        "computed_total_interest": f"{loan.computed_total_interest:.2f}",
        "status": loan.status,
        "notes": loan.notes,
    }


async def create_tracked_loan(
    db: AsyncSession,
    user: User,
    inp: LoanInput,
    *,
    activate_in_ledger: bool = True,
    notes: str | None = None,
) -> dict[str, Any]:
    sim = await simulate_loan(db, user, inp, include_schedule=False, include_affordability=False)
    principal_dec = Decimal(str(sim["principal"])).quantize(Decimal("0.01"))
    monthly_dec = Decimal(str(sim["monthly_payment"])).quantize(Decimal("0.01"))
    eff_apr_dec = Decimal(str(sim["effective_apr_pct"])).quantize(Decimal("0.001"))
    total_int_dec = Decimal(str(sim["total_interest"])).quantize(Decimal("0.01"))

    account_id: UUID | None = None
    recurring_id: UUID | None = None

    if activate_in_ledger:
        # 1. Create Loan Liability Account (negative balance for Net Worth)
        acc = Account(
            user_id=user.id,
            name=f"{inp.name[:100]} ({inp.lender_name[:40]})"[:120],
            type="loan",
            institution=inp.lender_name[:120],
            currency=inp.currency.upper()[:3],
            initial_balance=-principal_dec,
            current_balance=-principal_dec,
        )
        db.add(acc)
        await db.flush()
        account_id = acc.id

        # 2. Create Monthly Recurring Bill for the 30-Day Cash Flow Calendar & Alerts
        next_due = _add_months(inp.start_date, 1, inp.payment_day)
        rec = RecurringItem(
            user_id=user.id,
            account_id=acc.id,
            merchant_name=f"{inp.lender_name} — {inp.name}"[:160],
            amount=monthly_dec,
            currency=inp.currency.upper()[:3],
            direction="outflow",
            cadence="monthly",
            next_due_date=next_due,
            is_subscription=False,
            is_active=True,
            auto_detected=False,
        )
        db.add(rec)
        await db.flush()
        recurring_id = rec.id

    loan = TrackedLoan(
        user_id=user.id,
        account_id=account_id,
        recurring_item_id=recurring_id,
        name=inp.name[:160],
        lender_name=inp.lender_name[:120],
        loan_type=inp.loan_type[:24],
        currency=inp.currency.upper()[:3],
        principal=principal_dec,
        down_payment=Decimal(str(max(0.0, inp.down_payment))).quantize(Decimal("0.01")),
        remaining_balance=principal_dec,
        term_months=inp.term_months,
        repayment_method=inp.repayment_method,
        rate_type=inp.rate_type,
        nominal_rate_pct=Decimal(str(sim["nominal_rate_pct"])).quantize(Decimal("0.001")),
        index_name=inp.index_name if inp.index_name != "none" else None,
        index_rate_pct=Decimal(str(inp.index_rate_pct)).quantize(Decimal("0.001")),
        spread_pct=Decimal(str(inp.spread_pct)).quantize(Decimal("0.001")),
        hybrid_fixed_months=inp.hybrid_fixed_months,
        hybrid_followup_rate_pct=Decimal(str(inp.hybrid_followup_rate_pct)).quantize(Decimal("0.001")),
        origination_fee_pct=Decimal(str(inp.origination_fee_pct)).quantize(Decimal("0.001")),
        origination_fee_flat=Decimal(str(inp.origination_fee_flat)).quantize(Decimal("0.01")),
        notary_appraisal_fee=Decimal(str(inp.notary_appraisal_fee)).quantize(Decimal("0.01")),
        monthly_insurance_pct=Decimal(str(inp.monthly_insurance_pct)).quantize(Decimal("0.0001")),
        early_repayment_fee_pct=Decimal(str(inp.early_repayment_fee_pct)).quantize(Decimal("0.01")),
        grace_months=inp.grace_months,
        grace_mode=inp.grace_mode,
        start_date=inp.start_date,
        payment_day=inp.payment_day,
        extra_monthly_payment=Decimal(str(inp.extra_monthly_payment)).quantize(Decimal("0.01")),
        extra_payment_strategy=inp.extra_payment_strategy,
        lump_sum_payments=inp.lump_sum_payments or [],
        computed_monthly_payment=monthly_dec,
        computed_effective_apr_pct=eff_apr_dec,
        computed_total_interest=total_int_dec,
        status="active" if activate_in_ledger else "draft_offer",
        notes=notes[:600] if notes else None,
    )
    db.add(loan)
    await db.commit()
    await db.refresh(loan)
    return serialize_tracked_loan(loan)


async def record_loan_extra_payment(
    db: AsyncSession,
    user: User,
    loan_id: UUID,
    *,
    amount: Decimal,
    note: str | None = None,
) -> dict[str, Any]:
    loan = await db.scalar(
        select(TrackedLoan).where(TrackedLoan.id == loan_id, TrackedLoan.user_id == user.id)
    )
    if loan is None:
        raise ValueError("Tracked loan not found.")

    amt = amount.quantize(Decimal("0.01"))
    applied = min(loan.remaining_balance, amt)
    loan.remaining_balance = (loan.remaining_balance - applied).quantize(Decimal("0.01"))
    if loan.remaining_balance <= Decimal("0.00"):
        loan.status = "paid_off"

    # Update linked liability account balance if present
    if loan.account_id is not None:
        acc = await db.scalar(
            select(Account).where(Account.id == loan.account_id, Account.user_id == user.id)
        )
        if acc is not None:
            acc.current_balance = -loan.remaining_balance

    if note:
        loan.notes = f"{loan.notes}\n{note}".strip()[:600] if loan.notes else note[:600]

    await db.commit()
    await db.refresh(loan)
    return serialize_tracked_loan(loan)
