"""Freelancer & Georgian 1% Individual Entrepreneur (IE / RS.ge) Tax Autopilot Service."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.finance import Transaction
from app.models.tax import TaxIncomeEntry, TaxSettings
from app.models.user import User
from app.services.fx_service import FALLBACK_GEL_PER_UNIT, _get_gel_rate_map
from app.services.market_data_service import HTTP_HEADERS, NBG_URL

logger = logging.getLogger(__name__)

# In-memory cache of historical NBG GEL rates: (currency, YYYY-MM-DD) -> rate_per_unit
_HISTORICAL_NBG_CACHE: dict[tuple[str, str], Decimal] = {}


async def fetch_nbg_rate_for_date(currency: str, payment_date: date) -> tuple[Decimal, str]:
    """Fetch official NBG GEL exchange rate on `payment_date` (as required by RS.ge declarations).

    Returns `(nbg_rate_gel_per_unit, source)`.
    """
    ccy = (currency or "GEL").upper()[:3]
    if ccy == "GEL":
        return Decimal("1.000000"), "gel_native"

    iso_d = payment_date.isoformat()
    cache_key = (ccy, iso_d)
    if cache_key in _HISTORICAL_NBG_CACHE:
        return _HISTORICAL_NBG_CACHE[cache_key], "nbg_official_date"

    try:
        async with httpx.AsyncClient(timeout=6.0, headers=HTTP_HEADERS) as client:
            resp = await client.get(NBG_URL, params={"date": iso_d})
            if resp.status_code == 200:
                payload = resp.json()
                raw_list = payload[0].get("currencies", []) if isinstance(payload, list) and payload else []
                for item in raw_list:
                    if str(item.get("code") or "").upper() == ccy:
                        qty = max(1, int(item.get("quantity") or 1))
                        rate = float(item.get("rate") or 0.0)
                        if rate > 0:
                            per_unit = (Decimal(str(rate)) / Decimal(str(qty))).quantize(
                                Decimal("0.000001")
                            )
                            _HISTORICAL_NBG_CACHE[cache_key] = per_unit
                            return per_unit, "nbg_official_date"
    except Exception as exc:
        logger.warning("Historical NBG lookup failed for %s on %s: %s", ccy, iso_d, exc)

    # Fallback to latest live NBG / deterministic map
    gel_map, _, _, source = await _get_gel_rate_map()
    fallback_val = gel_map.get(ccy, FALLBACK_GEL_PER_UNIT.get(ccy, 1.0))
    rate_dec = Decimal(str(fallback_val)).quantize(Decimal("0.000001"))
    return rate_dec, source


async def get_or_create_tax_settings(db: AsyncSession, user: User) -> TaxSettings:
    row = await db.scalar(select(TaxSettings).where(TaxSettings.user_id == user.id))
    if row is not None:
        return row
    row = TaxSettings(
        user_id=user.id,
        regime="ge_ie_1pct",
        tax_rate_pct=Decimal("1.00"),
        annual_threshold_gel=Decimal("500000.00"),
        auto_tag_inflows=True,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


def compute_next_filing_deadline(today: date | None = None) -> tuple[date, int, str]:
    """Return `(deadline_date, days_left, filing_month_label)` for Georgian monthly 15th RS.ge filing."""
    ref = today or date.today()
    if ref.day <= 15:
        deadline = date(ref.year, ref.month, 15)
        # Filing on the 15th of current month covers the PREVIOUS month
        prev_m = 12 if ref.month == 1 else ref.month - 1
        prev_y = ref.year - 1 if ref.month == 1 else ref.year
        period_label = date(prev_y, prev_m, 1).strftime("%B %Y")
    else:
        next_m = 1 if ref.month == 12 else ref.month + 1
        next_y = ref.year + 1 if ref.month == 12 else ref.year
        deadline = date(next_y, next_m, 15)
        period_label = date(ref.year, ref.month, 1).strftime("%B %Y")
    return deadline, (deadline - ref).days, period_label


async def build_tax_summary(
    db: AsyncSession,
    user: User,
    *,
    year: int | None = None,
) -> dict[str, Any]:
    """Compute complete Georgian 1% IE / Freelance tax dashboard & RS.ge monthly breakdown."""
    target_year = year or date.today().year
    settings = await get_or_create_tax_settings(db, user)
    start_d = date(target_year, 1, 1)
    end_d = date(target_year, 12, 31)

    entries = (
        await db.scalars(
            select(TaxIncomeEntry)
            .where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= start_d,
                TaxIncomeEntry.received_date <= end_d,
            )
            .order_by(TaxIncomeEntry.received_date.desc(), TaxIncomeEntry.created_at.desc())
        )
    ).all()

    ytd_gel = Decimal("0.00")
    ytd_tax = Decimal("0.00")
    unpaid_tax = Decimal("0.00")
    by_month_gel: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    by_month_tax: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    by_month_count: dict[int, int] = defaultdict(int)
    by_month_undeclared: dict[int, int] = defaultdict(int)

    for e in entries:
        ytd_gel += e.gel_amount
        ytd_tax += e.tax_due_gel
        if not e.is_declared:
            unpaid_tax += e.tax_due_gel
            by_month_undeclared[e.received_date.month] += 1
        m = e.received_date.month
        by_month_gel[m] += e.gel_amount
        by_month_tax[m] += e.tax_due_gel
        by_month_count[m] += 1

    threshold = settings.annual_threshold_gel
    threshold_pct = (
        round(float((ytd_gel / threshold) * Decimal("100")), 2) if threshold > 0 else 0.0
    )
    remaining_cap = max(Decimal("0.00"), threshold - ytd_gel).quantize(Decimal("0.01"))

    today = date.today()
    curr_m = today.month if target_year == today.year else 12
    deadline, days_until_filing, filing_period = compute_next_filing_deadline(today)

    monthly_breakdown = []
    for m in range(1, 13):
        month_start = date(target_year, m, 1)
        due_m = 1 if m == 12 else m + 1
        due_y = target_year + 1 if m == 12 else target_year
        monthly_breakdown.append(
            {
                "month": f"{target_year:04d}-{m:02d}",
                "label": month_start.strftime("%b %Y"),
                "entries_count": by_month_count[m],
                "gel_turnover": f"{by_month_gel[m]:.2f}",
                "tax_due_gel": f"{by_month_tax[m]:.2f}",
                "undeclared_count": by_month_undeclared[m],
                "filing_due_date": date(due_y, due_m, 15).isoformat(),
                "is_fully_declared": by_month_count[m] > 0 and by_month_undeclared[m] == 0,
            }
        )

    return {
        "year": target_year,
        "settings": {
            "regime": settings.regime,
            "tax_rate_pct": f"{settings.tax_rate_pct:.2f}",
            "annual_threshold_gel": f"{settings.annual_threshold_gel:.2f}",
            "taxpayer_id": settings.taxpayer_id,
            "auto_tag_inflows": settings.auto_tag_inflows,
            "business_name": settings.business_name,
            "business_address": settings.business_address,
            "bank_name": settings.bank_name,
            "iban_gel": settings.iban_gel,
            "iban_usd": settings.iban_usd,
            "iban_eur": settings.iban_eur,
            "swift_code": settings.swift_code,
            "accountant_email": settings.accountant_email,
            "vat_threshold_gel": f"{settings.vat_threshold_gel:.2f}",
            "reserve_tax_pct": f"{settings.reserve_tax_pct:.2f}",
            "reserve_ops_pct": f"{settings.reserve_ops_pct:.2f}",
            "reserve_savings_pct": f"{settings.reserve_savings_pct:.2f}",
        },
        "ytd_gel_turnover": f"{ytd_gel:.2f}",
        "annual_threshold_gel": f"{threshold:.2f}",
        "threshold_pct": threshold_pct,
        "threshold_warning": threshold_pct >= 80.0,
        "remaining_until_cap_gel": f"{remaining_cap:.2f}",
        "ytd_tax_gel": f"{ytd_tax:.2f}",
        "unpaid_tax_reserve_gel": f"{unpaid_tax:.2f}",
        "current_month_gel": f"{by_month_gel[curr_m]:.2f}",
        "current_month_tax_gel": f"{by_month_tax[curr_m]:.2f}",
        "next_filing_deadline": deadline.isoformat(),
        "days_until_filing": days_until_filing,
        "filing_period_label": filing_period,
        "monthly_breakdown": monthly_breakdown,
        "entries": [
            {
                "id": str(e.id),
                "transaction_id": str(e.transaction_id) if e.transaction_id else None,
                "received_date": e.received_date.isoformat(),
                "client_name": e.client_name,
                "invoice_ref": e.invoice_ref,
                "amount": f"{e.amount:.2f}",
                "currency": e.currency,
                "nbg_rate": f"{e.nbg_rate:.6f}",
                "gel_amount": f"{e.gel_amount:.2f}",
                "tax_rate_pct": f"{e.tax_rate_pct:.2f}",
                "tax_due_gel": f"{e.tax_due_gel:.2f}",
                "is_declared": e.is_declared,
                "is_georgian_source": e.is_georgian_source,
                "notes": e.notes,
            }
            for e in entries
        ],
    }


async def sync_ledger_inflows_to_tax(
    db: AsyncSession,
    user: User,
    *,
    year: int | None = None,
) -> dict[str, Any]:
    """Scan non-transfer ledger inflows for `year` and import untagged ones with historical NBG rates."""
    target_year = year or date.today().year
    settings = await get_or_create_tax_settings(db, user)
    start_d = date(target_year, 1, 1)
    end_d = date(target_year, 12, 31)

    existing_tx_ids = set(
        (
            await db.scalars(
                select(TaxIncomeEntry.transaction_id).where(
                    TaxIncomeEntry.user_id == user.id,
                    TaxIncomeEntry.transaction_id.is_not(None),
                )
            )
        ).all()
    )

    inflows = (
        await db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.direction == "inflow",
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= start_d,
                Transaction.occurred_at <= end_d,
            )
            .order_by(Transaction.occurred_at.asc())
        )
    ).all()

    imported = 0
    for tx in inflows:
        if tx.id in existing_tx_ids:
            continue
        nbg_rate, _ = await fetch_nbg_rate_for_date(tx.currency, tx.occurred_at)
        gel_amt = (tx.amount * nbg_rate).quantize(Decimal("0.01"))
        tax_due = (gel_amt * settings.tax_rate_pct / Decimal("100")).quantize(Decimal("0.01"))
        db.add(
            TaxIncomeEntry(
                user_id=user.id,
                transaction_id=tx.id,
                received_date=tx.occurred_at,
                client_name=tx.merchant_clean[:160],
                amount=tx.amount,
                currency=tx.currency.upper()[:3],
                nbg_rate=nbg_rate,
                gel_amount=gel_amt,
                tax_rate_pct=settings.tax_rate_pct,
                tax_due_gel=tax_due,
                is_declared=False,
                notes=tx.description[:300] if tx.description else None,
            )
        )
        imported += 1

    if imported:
        await db.commit()

    return {"year": target_year, "imported_count": imported, "scanned_inflows": len(inflows)}
