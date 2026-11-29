"""Georgian Accounting Suite API: Bilingual Invoices, Accountant Pack, P&L, VAT Radar, Calendar & Safe Draw."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.accounting import ClientInvoice
from app.models.user import User
from app.services.accounting_service import (
    _serialize_invoice,
    auto_tag_business_expenses,
    compute_payment_split,
    compute_pnl_and_regime_comparison,
    compute_vat_and_reverse_charge_radar,
    create_client_invoice,
    email_accountant_pack,
    generate_accountant_pack_xlsx,
    generate_accountant_pack_zip,
    get_compliance_calendar,
    list_client_invoices,
    log_tax_reserve_transfer,
    mark_invoice_paid,
    render_bilingual_invoice_html,
    send_client_invoice_email,
    upsert_compliance_filing,
)
from app.services.tax_service import get_or_create_tax_settings

router = APIRouter(prefix="/accounting", tags=["Accounting & Georgian Bookkeeping"])


class InvoiceLineItemIn(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    quantity: float = Field(default=1.0, gt=0)
    unit: str = Field(default="service", max_length=32)
    unit_price: Decimal = Field(gt=Decimal("0"))


class ClientInvoiceCreate(BaseModel):
    invoice_number: str | None = Field(default=None, max_length=48)
    language: str = Field(default="bilingual")
    client_name: str = Field(min_length=1, max_length=180)
    client_email: str | None = Field(default=None, max_length=255)
    client_tin: str | None = Field(default=None, max_length=32)
    client_address: str | None = Field(default=None, max_length=300)
    is_georgian_client: bool = False
    issue_date: date
    due_date: date
    currency: str = Field(default="USD", min_length=3, max_length=3)
    vat_rate_pct: Decimal = Field(default=Decimal("0.00"), ge=Decimal("0"), le=Decimal("30"))
    items: list[InvoiceLineItemIn] = Field(min_length=1)
    notes: str | None = Field(default=None, max_length=600)


class MarkInvoicePaidRequest(BaseModel):
    paid_date: date | None = None
    account_id: UUID | None = None


class AccountantEmailRequest(BaseModel):
    year: int = Field(ge=2020, le=2035)
    month: int | None = Field(default=None, ge=1, le=12)
    recipient_email: str | None = Field(default=None, max_length=255)


class ComplianceFilingUpsert(BaseModel):
    filing_type: str = Field(max_length=32)
    title: str = Field(max_length=180)
    due_date: date
    status: str = Field(default="filed")
    rs_confirmation_number: str | None = Field(default=None, max_length=80)
    tax_amount_gel: Decimal | None = Field(default=None, ge=Decimal("0"))
    vault_document_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=500)


class ReserveTransferRequest(BaseModel):
    from_account_id: UUID
    to_account_id: UUID
    amount: Decimal = Field(gt=Decimal("0"))
    note: str = Field(default="RS.ge Tax Reserve Transfer", max_length=240)


# --- #1 Bilingual Client Invoicing & AR ---


@router.get("/invoices")
async def get_invoices(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await list_client_invoices(db, current_user)


@router.post("/invoices", status_code=status.HTTP_201_CREATED)
async def create_invoice(
    payload: ClientInvoiceCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await create_client_invoice(
        db,
        current_user,
        invoice_number=payload.invoice_number,
        language=payload.language,
        client_name=payload.client_name,
        client_email=payload.client_email,
        client_tin=payload.client_tin,
        client_address=payload.client_address,
        is_georgian_client=payload.is_georgian_client,
        issue_date=payload.issue_date,
        due_date=payload.due_date,
        currency=payload.currency,
        vat_rate_pct=payload.vat_rate_pct,
        items=[it.model_dump() for it in payload.items],
        notes=payload.notes,
    )


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_invoice(
    invoice_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    inv = await db.scalar(
        select(ClientInvoice).where(ClientInvoice.id == invoice_id, ClientInvoice.user_id == current_user.id)
    )
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    await db.delete(inv)
    await db.commit()


@router.post("/invoices/{invoice_id}/send")
async def send_invoice(
    invoice_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await send_client_invoice_email(db, current_user, invoice_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/invoices/{invoice_id}/mark-paid")
async def mark_paid(
    invoice_id: UUID,
    payload: MarkInvoicePaidRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await mark_invoice_paid(
            db,
            current_user,
            invoice_id,
            paid_date=payload.paid_date if payload else None,
            account_id=payload.account_id if payload else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/invoices/{invoice_id}/print-html")
async def get_invoice_print_html(
    invoice_id: UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    inv = await db.scalar(
        select(ClientInvoice).where(ClientInvoice.id == invoice_id, ClientInvoice.user_id == current_user.id)
    )
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    settings = await get_or_create_tax_settings(db, current_user)
    return HTMLResponse(content=render_bilingual_invoice_html(inv, settings, current_user))


@router.patch("/invoices/{invoice_id}/status")
async def update_invoice_status(
    invoice_id: UUID,
    new_status: str = Query(..., pattern="^(draft|sent|cancelled)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    inv = await db.scalar(
        select(ClientInvoice).where(ClientInvoice.id == invoice_id, ClientInvoice.user_id == current_user.id)
    )
    if inv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found.")
    inv.status = new_status
    await db.commit()
    await db.refresh(inv)
    return _serialize_invoice(inv)


# --- #2 Monthly Accountant Pack (Excel / ZIP / Email) ---


@router.get("/accountant-pack/export")
async def export_accountant_pack(
    year: int = Query(default_factory=lambda: date.today().year, ge=2020, le=2035),
    month: int | None = Query(default=None, ge=1, le=12),
    fmt: str = Query(default="xlsx", pattern="^(xlsx|zip)$"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    tag = f"{year}_{month:02d}" if month else f"{year}_full"
    if fmt == "zip":
        data = await generate_accountant_pack_zip(db, current_user, year=year, month=month)
        return Response(
            content=data,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="Financinio_Accountant_Pack_{tag}.zip"'},
        )
    data = await generate_accountant_pack_xlsx(db, current_user, year=year, month=month)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="Financinio_Accountant_Pack_{tag}.xlsx"'},
    )


@router.post("/accountant-pack/email")
async def send_accountant_pack_email(
    payload: AccountantEmailRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await email_accountant_pack(
            db,
            current_user,
            year=payload.year,
            month=payload.month,
            recipient_email=payload.recipient_email,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


# --- #3 Business P&L + Auto-Tag SaaS + Regime Comparator ---


@router.get("/pnl")
async def get_pnl_report(
    year: int | None = Query(default=None, ge=2020, le=2035),
    month: int | None = Query(default=None, ge=1, le=12),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await compute_pnl_and_regime_comparison(db, current_user, year=year, month=month)


@router.post("/expenses/auto-tag")
async def run_auto_tag_business_expenses(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await auto_tag_business_expenses(db, current_user)


# --- #4 Georgia 100k GEL VAT Rolling Radar & 18% Reverse-Charge VAT ---


@router.get("/vat-radar")
async def get_vat_radar(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await compute_vat_and_reverse_charge_radar(db, current_user)


# --- #5 Georgian Tax Compliance Calendar & Archive ---


@router.get("/calendar")
async def get_tax_calendar(
    year: int | None = Query(default=None, ge=2020, le=2035),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await get_compliance_calendar(db, current_user, year=year)


@router.put("/calendar/{period_key:path}")
async def update_tax_calendar_item(
    period_key: str,
    payload: ComplianceFilingUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await upsert_compliance_filing(
        db,
        current_user,
        period_key=period_key,
        filing_type=payload.filing_type,
        title=payload.title,
        due_date=payload.due_date,
        status=payload.status,
        rs_confirmation_number=payload.rs_confirmation_number,
        tax_amount_gel=payload.tax_amount_gel,
        vault_document_id=payload.vault_document_id,
        notes=payload.notes,
    )


# --- #6 Payment Split & Tax-Reserve Autopilot ("Owner's Safe Draw") ---


@router.get("/payment-split")
async def preview_payment_split(
    amount: Decimal = Query(gt=Decimal("0")),
    currency: str = Query(default="USD", min_length=3, max_length=3),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await compute_payment_split(db, current_user, amount=amount, currency=currency)


@router.post("/payment-split/log-transfer")
async def create_reserve_transfer(
    payload: ReserveTransferRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await log_tax_reserve_transfer(
            db,
            current_user,
            from_account_id=payload.from_account_id,
            to_account_id=payload.to_account_id,
            amount=payload.amount,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
