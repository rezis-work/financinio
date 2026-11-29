"""Freelancer & Georgian 1% Individual Entrepreneur (IE / RS.ge) Tax Autopilot API."""

from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.tax import TaxIncomeEntry
from app.models.user import User
from app.services.tax_service import (
    build_tax_summary,
    fetch_nbg_rate_for_date,
    get_or_create_tax_settings,
    sync_ledger_inflows_to_tax,
)

router = APIRouter(prefix="/tax", tags=["Tax & Georgian 1% IE Autopilot"])


class TaxSettingsUpdate(BaseModel):
    regime: str | None = Field(default=None, max_length=32)
    tax_rate_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("50"))
    annual_threshold_gel: Decimal | None = Field(default=None, gt=Decimal("0"))
    taxpayer_id: str | None = Field(default=None, max_length=32)
    auto_tag_inflows: bool | None = None
    business_name: str | None = Field(default=None, max_length=180)
    business_address: str | None = Field(default=None, max_length=300)
    bank_name: str | None = Field(default=None, max_length=120)
    iban_gel: str | None = Field(default=None, max_length=64)
    iban_usd: str | None = Field(default=None, max_length=64)
    iban_eur: str | None = Field(default=None, max_length=64)
    swift_code: str | None = Field(default=None, max_length=32)
    accountant_email: str | None = Field(default=None, max_length=255)
    vat_threshold_gel: Decimal | None = Field(default=None, gt=Decimal("0"))
    reserve_tax_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("50"))
    reserve_ops_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("80"))
    reserve_savings_pct: Decimal | None = Field(default=None, ge=Decimal("0"), le=Decimal("80"))


class TaxIncomeCreate(BaseModel):
    received_date: date
    client_name: str = Field(min_length=1, max_length=160)
    invoice_ref: str | None = Field(default=None, max_length=80)
    amount: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(default="USD", min_length=3, max_length=3)
    nbg_rate_override: Decimal | None = Field(default=None, gt=Decimal("0"))
    transaction_id: UUID | None = None
    is_declared: bool = False
    is_georgian_source: bool = False
    notes: str | None = Field(default=None, max_length=500)


class TaxIncomeUpdate(BaseModel):
    received_date: date | None = None
    client_name: str | None = Field(default=None, min_length=1, max_length=160)
    invoice_ref: str | None = Field(default=None, max_length=80)
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_declared: bool | None = None
    is_georgian_source: bool | None = None
    notes: str | None = Field(default=None, max_length=500)


@router.get("/summary")
async def get_tax_summary(
    year: int | None = Query(default=None, ge=2020, le=2035),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await build_tax_summary(db, current_user, year=year)


@router.get("/nbg-rate")
async def preview_nbg_rate_for_date(
    currency: str = Query(default="USD", min_length=3, max_length=3),
    payment_date: date = Query(...),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Preview official NBG GEL rate on a specific invoice payment date."""
    rate, source = await fetch_nbg_rate_for_date(currency, payment_date)
    return {
        "currency": currency.upper(),
        "payment_date": payment_date.isoformat(),
        "nbg_rate": f"{rate:.6f}",
        "source": source,
    }


@router.patch("/settings")
async def update_tax_settings(
    payload: TaxSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = await get_or_create_tax_settings(db, current_user)
    if payload.regime is not None:
        settings.regime = payload.regime.strip()[:32]
    if payload.tax_rate_pct is not None:
        settings.tax_rate_pct = payload.tax_rate_pct.quantize(Decimal("0.01"))
    if payload.annual_threshold_gel is not None:
        settings.annual_threshold_gel = payload.annual_threshold_gel.quantize(Decimal("0.01"))
    if payload.taxpayer_id is not None:
        settings.taxpayer_id = payload.taxpayer_id.strip()[:32] or None
    if payload.auto_tag_inflows is not None:
        settings.auto_tag_inflows = payload.auto_tag_inflows
    for field_name, max_len in (
        ("business_name", 180),
        ("business_address", 300),
        ("bank_name", 120),
        ("iban_gel", 64),
        ("iban_usd", 64),
        ("iban_eur", 64),
        ("swift_code", 32),
        ("accountant_email", 255),
    ):
        val = getattr(payload, field_name)
        if val is not None:
            setattr(settings, field_name, val.strip()[:max_len] or None)
    if payload.vat_threshold_gel is not None:
        settings.vat_threshold_gel = payload.vat_threshold_gel.quantize(Decimal("0.01"))
    if payload.reserve_tax_pct is not None:
        settings.reserve_tax_pct = payload.reserve_tax_pct.quantize(Decimal("0.01"))
    if payload.reserve_ops_pct is not None:
        settings.reserve_ops_pct = payload.reserve_ops_pct.quantize(Decimal("0.01"))
    if payload.reserve_savings_pct is not None:
        settings.reserve_savings_pct = payload.reserve_savings_pct.quantize(Decimal("0.01"))
    await db.commit()
    await db.refresh(settings)
    return {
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
    }


@router.post("/entries", status_code=status.HTTP_201_CREATED)
async def create_tax_income_entry(
    payload: TaxIncomeCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    settings = await get_or_create_tax_settings(db, current_user)
    ccy = payload.currency.upper()
    if payload.nbg_rate_override is not None:
        nbg_rate = payload.nbg_rate_override.quantize(Decimal("0.000001"))
    else:
        nbg_rate, _ = await fetch_nbg_rate_for_date(ccy, payload.received_date)

    amt = payload.amount.quantize(Decimal("0.01"))
    gel_amt = (amt * nbg_rate).quantize(Decimal("0.01"))
    tax_due = (gel_amt * settings.tax_rate_pct / Decimal("100")).quantize(Decimal("0.01"))

    entry = TaxIncomeEntry(
        user_id=current_user.id,
        transaction_id=payload.transaction_id,
        received_date=payload.received_date,
        client_name=payload.client_name.strip()[:160],
        invoice_ref=payload.invoice_ref.strip()[:80] if payload.invoice_ref else None,
        amount=amt,
        currency=ccy,
        nbg_rate=nbg_rate,
        gel_amount=gel_amt,
        tax_rate_pct=settings.tax_rate_pct,
        tax_due_gel=tax_due,
        is_declared=payload.is_declared,
        is_georgian_source=payload.is_georgian_source,
        notes=payload.notes.strip()[:500] if payload.notes else None,
    )
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return {
        "id": str(entry.id),
        "received_date": entry.received_date.isoformat(),
        "client_name": entry.client_name,
        "invoice_ref": entry.invoice_ref,
        "amount": f"{entry.amount:.2f}",
        "currency": entry.currency,
        "nbg_rate": f"{entry.nbg_rate:.6f}",
        "gel_amount": f"{entry.gel_amount:.2f}",
        "tax_rate_pct": f"{entry.tax_rate_pct:.2f}",
        "tax_due_gel": f"{entry.tax_due_gel:.2f}",
        "is_declared": entry.is_declared,
        "is_georgian_source": entry.is_georgian_source,
        "notes": entry.notes,
    }


@router.post("/sync-inflows")
async def sync_tax_inflows(
    year: int | None = Query(default=None, ge=2020, le=2035),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await sync_ledger_inflows_to_tax(db, current_user, year=year)


@router.patch("/entries/{entry_id}")
async def update_tax_entry(
    entry_id: UUID,
    payload: TaxIncomeUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    entry = await db.scalar(
        select(TaxIncomeEntry).where(
            TaxIncomeEntry.id == entry_id, TaxIncomeEntry.user_id == current_user.id
        )
    )
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tax entry not found.")

    recompute = False
    if payload.received_date is not None and payload.received_date != entry.received_date:
        entry.received_date = payload.received_date
        recompute = True
    if payload.currency is not None and payload.currency.upper() != entry.currency:
        entry.currency = payload.currency.upper()
        recompute = True
    if payload.amount is not None:
        entry.amount = payload.amount.quantize(Decimal("0.01"))
        recompute = True
    if payload.client_name is not None:
        entry.client_name = payload.client_name.strip()[:160]
    if payload.invoice_ref is not None:
        entry.invoice_ref = payload.invoice_ref.strip()[:80] or None
    if payload.is_declared is not None:
        entry.is_declared = payload.is_declared
    if payload.is_georgian_source is not None:
        entry.is_georgian_source = payload.is_georgian_source
    if payload.notes is not None:
        entry.notes = payload.notes.strip()[:500] or None

    if recompute:
        nbg_rate, _ = await fetch_nbg_rate_for_date(entry.currency, entry.received_date)
        entry.nbg_rate = nbg_rate
        entry.gel_amount = (entry.amount * nbg_rate).quantize(Decimal("0.01"))
        entry.tax_due_gel = (entry.gel_amount * entry.tax_rate_pct / Decimal("100")).quantize(
            Decimal("0.01")
        )

    await db.commit()
    await db.refresh(entry)
    return {
        "id": str(entry.id),
        "received_date": entry.received_date.isoformat(),
        "client_name": entry.client_name,
        "amount": f"{entry.amount:.2f}",
        "currency": entry.currency,
        "nbg_rate": f"{entry.nbg_rate:.6f}",
        "gel_amount": f"{entry.gel_amount:.2f}",
        "tax_due_gel": f"{entry.tax_due_gel:.2f}",
        "is_declared": entry.is_declared,
        "is_georgian_source": entry.is_georgian_source,
    }


@router.delete("/entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tax_entry(
    entry_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    entry = await db.scalar(
        select(TaxIncomeEntry).where(
            TaxIncomeEntry.id == entry_id, TaxIncomeEntry.user_id == current_user.id
        )
    )
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tax entry not found.")
    await db.delete(entry)
    await db.commit()


@router.get("/export/rs-csv")
async def export_rs_declaration_csv(
    year: int | None = Query(default=None, ge=2020, le=2035),
    month: int | None = Query(default=None, ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export RS.ge-ready Georgian 1% IE monthly/annual income declaration CSV."""
    target_year = year or date.today().year
    summary = await build_tax_summary(db, current_user, year=target_year)
    entries = summary["entries"]
    if month is not None:
        prefix = f"{target_year:04d}-{month:02d}"
        entries = [e for e in entries if e["received_date"].startswith(prefix)]

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Received Date",
            "Client / Payer",
            "Invoice Ref",
            "Currency",
            "Original Amount",
            "Official NBG Rate (GEL)",
            "Taxable Turnover (GEL)",
            "Tax Rate (%)",
            "Tax Due (GEL)",
            "Declared on RS.ge",
        ]
    )
    total_gel = Decimal("0.00")
    total_tax = Decimal("0.00")
    for e in entries:
        total_gel += Decimal(e["gel_amount"])
        total_tax += Decimal(e["tax_due_gel"])
        writer.writerow(
            [
                e["received_date"],
                e["client_name"],
                e["invoice_ref"] or "",
                e["currency"],
                e["amount"],
                e["nbg_rate"],
                e["gel_amount"],
                e["tax_rate_pct"],
                e["tax_due_gel"],
                "Yes" if e["is_declared"] else "Pending",
            ]
        )
    writer.writerow([])
    writer.writerow(["TOTAL", "", "", "GEL", "", "", f"{total_gel:.2f}", "", f"{total_tax:.2f}", ""])

    suffix = f"{target_year}_{month:02d}" if month else f"{target_year}"
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="financinio_rs_ge_ie_{suffix}.csv"'
        },
    )
