"""Georgian Accounting & Bookkeeping Suite Service (All 6 Accountant Features).

Features:
  1. Bilingual EN/KA Client Invoicing + AR Tracker + Printable HTML/PDF + Resend Send
  2. 1-Click Monthly Accountant Pack (4-Sheet openpyxl Excel + ZIP Bundle + Email to Accountant)
  3. Business vs. Personal P&L + Auto-Tag SaaS + Georgian Tax Regime Comparator (1% IE vs 20% IE vs LLC Estonian)
  4. Georgia 100,000 GEL Rolling 12-Month VAT Threshold Radar & 18% Reverse-Charge VAT (უკუდაბეგვრა)
  5. Georgian Tax Compliance Calendar + Filing Confirmation Archive (15th monthly, Mar 31, Nov 1/15 Property Tax)
  6. Client Payment Split & Tax-Reserve Autopilot ("Owner's Safe Draw")
"""

from __future__ import annotations

import csv
import io
import zipfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from html import escape as html_esc
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.accounting import ClientInvoice, TaxFilingChecklist
from app.models.base import utcnow
from app.models.finance import Account, Category, Transaction
from app.models.rs_ge import RsGeDocumentLink
from app.models.tax import TaxIncomeEntry, TaxSettings
from app.models.user import User
from app.services.email_service import _wrap_email_shell, send_via_resend
from app.services.fx_service import FALLBACK_GEL_PER_UNIT, _get_gel_rate_map
from app.services.ledger_service import compute_transaction_fingerprint, recalculate_account_balance
from app.services.tax_service import fetch_nbg_rate_for_date, get_or_create_tax_settings

# Known foreign B2B SaaS / Cloud / Ad vendors typically subject to Georgia 18% Reverse-Charge VAT
_FOREIGN_B2B_SAAS_PATTERNS = (
    "amazon web services",
    "aws",
    "openai",
    "anthropic",
    "github",
    "figma",
    "cursor",
    "hetzner",
    "digitalocean",
    "vercel",
    "fly.io",
    "cloudflare",
    "meta ads",
    "facebook ads",
    "facebk",
    "google ads",
    "google cloud",
    "google workspace",
    "upwork",
    "fiverr",
    "adobe",
    "notion",
    "linear",
    "slack",
    "zoom",
    "namecheap",
    "godaddy",
    "stripe",
    "twilio",
    "resend",
    "sentry",
    "datadog",
    "jetbrains",
    "heroku",
    "supabase",
    "neon.tech",
    "upstash",
)

# Local Georgian business expense patterns (business deductible, NOT foreign reverse-charge)
_LOCAL_BUSINESS_PATTERNS = (
    "regus",
    "terminal coworking",
    "impact hub",
    "lokal tbilisi",
    "fabrika coworking",
    "magticom business",
    "silknet business",
    "office supply",
    "notary",
    "accountant",
    "accounting",
    "ბუღალტ",
    "ნოტარიუს",
)


def _to_gel(tx: Transaction, gel_map: dict[str, float]) -> Decimal:
    ccy = (tx.currency or "GEL").upper()
    if ccy == "GEL":
        return tx.amount.quantize(Decimal("0.01"))
    rate = Decimal(str(gel_map.get(ccy, FALLBACK_GEL_PER_UNIT.get(ccy, 1.0))))
    return (tx.amount * rate).quantize(Decimal("0.01"))


# --- 1. Bilingual EN/KA Client Invoicing & AR Tracker ---


def _serialize_invoice(inv: ClientInvoice, today: date | None = None) -> dict[str, Any]:
    ref = today or date.today()
    effective_status = inv.status
    if effective_status == "sent" and inv.due_date < ref:
        effective_status = "overdue"
    days_overdue = (ref - inv.due_date).days if effective_status == "overdue" else 0
    return {
        "id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "language": inv.language,
        "status": effective_status,
        "client_name": inv.client_name,
        "client_email": inv.client_email,
        "client_tin": inv.client_tin,
        "client_address": inv.client_address,
        "is_georgian_client": inv.is_georgian_client,
        "issue_date": inv.issue_date.isoformat(),
        "due_date": inv.due_date.isoformat(),
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
        "days_overdue": max(0, days_overdue),
        "currency": inv.currency,
        "subtotal": f"{inv.subtotal:.2f}",
        "vat_rate_pct": f"{inv.vat_rate_pct:.2f}",
        "vat_amount": f"{inv.vat_amount:.2f}",
        "total_amount": f"{inv.total_amount:.2f}",
        "items": inv.items or [],
        "notes": inv.notes,
        "tax_income_entry_id": str(inv.tax_income_entry_id) if inv.tax_income_entry_id else None,
        "rs_invoice_id": inv.rs_invoice_id,
    }


async def list_client_invoices(db: AsyncSession, user: User) -> dict[str, Any]:
    today = date.today()
    rows = (
        await db.scalars(
            select(ClientInvoice)
            .where(ClientInvoice.user_id == user.id)
            .order_by(ClientInvoice.issue_date.desc(), ClientInvoice.created_at.desc())
        )
    ).all()
    gel_map, _, _, _ = await _get_gel_rate_map()

    serialized = [_serialize_invoice(r, today) for r in rows]
    outstanding_gel = Decimal("0.00")
    overdue_gel = Decimal("0.00")
    paid_ytd_gel = Decimal("0.00")
    overdue_count = 0

    for inv, dto in zip(rows, serialized, strict=False):
        rate = Decimal(
            str(gel_map.get(inv.currency.upper(), FALLBACK_GEL_PER_UNIT.get(inv.currency.upper(), 1.0)))
        )
        gel_val = (inv.total_amount * rate).quantize(Decimal("0.01"))
        if dto["status"] in ("sent", "overdue", "draft"):
            if dto["status"] != "draft":
                outstanding_gel += gel_val
            if dto["status"] == "overdue":
                overdue_gel += gel_val
                overdue_count += 1
        elif dto["status"] == "paid" and inv.issue_date.year == today.year:
            paid_ytd_gel += gel_val

    return {
        "count": len(serialized),
        "outstanding_gel": f"{outstanding_gel:.2f}",
        "overdue_gel": f"{overdue_gel:.2f}",
        "overdue_count": overdue_count,
        "paid_ytd_gel": f"{paid_ytd_gel:.2f}",
        "items": serialized,
    }


async def create_client_invoice(
    db: AsyncSession,
    user: User,
    *,
    client_name: str,
    client_email: str | None,
    client_tin: str | None,
    client_address: str | None,
    is_georgian_client: bool,
    issue_date: date,
    due_date: date,
    currency: str,
    vat_rate_pct: Decimal,
    language: str,
    items: list[dict[str, Any]],
    notes: str | None,
    invoice_number: str | None = None,
) -> dict[str, Any]:
    if not invoice_number:
        existing_count = len(
            (
                await db.scalars(
                    select(ClientInvoice.id).where(ClientInvoice.user_id == user.id)
                )
            ).all()
        )
        invoice_number = f"INV-{issue_date.year}-{existing_count + 1:03d}"

    clean_items: list[dict[str, Any]] = []
    subtotal = Decimal("0.00")
    for it in items:
        qty = Decimal(str(it.get("quantity", 1))).quantize(Decimal("0.01"))
        price = Decimal(str(it.get("unit_price", 0))).quantize(Decimal("0.01"))
        line_total = (qty * price).quantize(Decimal("0.01"))
        subtotal += line_total
        clean_items.append(
            {
                "description": str(it.get("description") or "Service")[:200],
                "quantity": float(qty),
                "unit": str(it.get("unit") or "service")[:32],
                "unit_price": f"{price:.2f}",
                "line_total": f"{line_total:.2f}",
            }
        )

    vat_pct = vat_rate_pct.quantize(Decimal("0.01"))
    vat_amt = (subtotal * vat_pct / Decimal("100")).quantize(Decimal("0.01"))
    total_amt = (subtotal + vat_amt).quantize(Decimal("0.01"))

    inv = ClientInvoice(
        user_id=user.id,
        invoice_number=invoice_number.strip()[:48],
        language=language if language in ("bilingual", "en", "ka") else "bilingual",
        status="draft",
        client_name=client_name.strip()[:180],
        client_email=client_email.strip()[:255] if client_email else None,
        client_tin=client_tin.strip()[:32] if client_tin else None,
        client_address=client_address.strip()[:300] if client_address else None,
        is_georgian_client=is_georgian_client,
        issue_date=issue_date,
        due_date=due_date,
        currency=currency.upper()[:3],
        subtotal=subtotal,
        vat_rate_pct=vat_pct,
        vat_amount=vat_amt,
        total_amount=total_amt,
        items=clean_items,
        notes=notes.strip()[:600] if notes else None,
    )
    db.add(inv)
    await db.commit()
    await db.refresh(inv)
    return _serialize_invoice(inv)


def render_bilingual_invoice_html(
    inv: ClientInvoice,
    settings: TaxSettings,
    user: User,
) -> str:
    """Render a clean print/PDF-ready Bilingual (English / Georgian) Tax Invoice HTML document."""
    lang = inv.language or "bilingual"
    seller_name = html_esc(settings.business_name or user.full_name or user.email)
    seller_tin = html_esc(settings.taxpayer_id or "—")
    seller_addr = html_esc(settings.business_address or "Tbilisi, Georgia")
    bank_name = html_esc(settings.bank_name or "Bank of Georgia / TBC Bank")
    iban_by_ccy = {
        "GEL": settings.iban_gel,
        "USD": settings.iban_usd or settings.iban_gel,
        "EUR": settings.iban_eur or settings.iban_gel,
    }
    chosen_iban = html_esc(
        iban_by_ccy.get(inv.currency.upper()) or settings.iban_gel or settings.iban_usd or "—"
    )
    swift = html_esc(settings.swift_code or "—")

    def lbl(en: str, ka: str) -> str:
        if lang == "en":
            return en
        if lang == "ka":
            return ka
        return f"{en} / {ka}"

    rows_html = []
    for idx, it in enumerate(inv.items or [], start=1):
        rows_html.append(
            f"""<tr>
              <td style="padding:10px 8px;border-bottom:1px solid #e2e8f0;color:#64748b;">{idx}</td>
              <td style="padding:10px 8px;border-bottom:1px solid #e2e8f0;font-weight:600;color:#0f172a;">{html_esc(str(it.get('description', '')))}</td>
              <td style="padding:10px 8px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;">{it.get('quantity', 1)} {html_esc(str(it.get('unit', '')))}</td>
              <td style="padding:10px 8px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;">{inv.currency} {html_esc(str(it.get('unit_price', '0.00')))}</td>
              <td style="padding:10px 8px;border-bottom:1px solid #e2e8f0;text-align:right;font-family:monospace;font-weight:700;">{inv.currency} {html_esc(str(it.get('line_total', '0.00')))}</td>
            </tr>"""
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html_esc(inv.invoice_number)} — {html_esc(inv.client_name)}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; color:#0f172a; margin:0; padding:32px; background:#f8fafc; }}
    .sheet {{ max-width:820px; margin:0 auto; background:#ffffff; border:1px solid #e2e8f0; border-radius:16px; padding:40px; box-shadow:0 8px 30px rgba(15,23,42,0.06); }}
    .print-bar {{ max-width:820px; margin:0 auto 16px; display:flex; justify-content:flex-end; gap:8px; }}
    .btn {{ background:#10b981; color:#020617; border:none; border-radius:10px; padding:10px 18px; font-weight:700; cursor:pointer; font-size:13px; }}
    @media print {{ body {{ background:#fff; padding:0; }} .sheet {{ border:none; box-shadow:none; padding:16px; }} .print-bar {{ display:none; }} }}
  </style>
</head>
<body>
  <div class="print-bar">
    <button class="btn" onclick="window.print()">Print / Save PDF</button>
  </div>
  <div class="sheet">
    <div style="display:flex;justify-content:space-between;align-items:flex-start;border-bottom:2px solid #0f172a;padding-bottom:20px;margin-bottom:24px;">
      <div>
        <div style="font-size:11px;font-weight:800;letter-spacing:0.12em;color:#059669;text-transform:uppercase;">{lbl("INVOICE", "ინვოისი")}</div>
        <h1 style="margin:4px 0 0;font-size:26px;letter-spacing:-0.02em;">{html_esc(inv.invoice_number)}</h1>
        <div style="font-size:12px;color:#475569;margin-top:6px;">
          {lbl("Issue Date", "გამოწერის თარიღი")}: <strong>{inv.issue_date.isoformat()}</strong> &nbsp;·&nbsp;
          {lbl("Due Date", "გადახდის ვადა")}: <strong>{inv.due_date.isoformat()}</strong>
        </div>
      </div>
      <div style="text-align:right;">
        <div style="font-size:18px;font-weight:800;">{seller_name}</div>
        <div style="font-size:12px;color:#475569;margin-top:3px;">{lbl("TIN / ID", "ს/კ")}: {seller_tin}</div>
        <div style="font-size:12px;color:#475569;">{seller_addr}</div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:20px;margin-bottom:26px;">
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:14px 16px;">
        <div style="font-size:10px;font-weight:800;text-transform:uppercase;color:#64748b;margin-bottom:6px;">{lbl("Bill To", "მიმღები / დამკვეთი")}</div>
        <div style="font-size:15px;font-weight:700;">{html_esc(inv.client_name)}</div>
        {f'<div style="font-size:12px;color:#475569;margin-top:2px;">TIN / ID: {html_esc(inv.client_tin)}</div>' if inv.client_tin else ''}
        {f'<div style="font-size:12px;color:#475569;">{html_esc(inv.client_address)}</div>' if inv.client_address else ''}
        {f'<div style="font-size:12px;color:#475569;">{html_esc(inv.client_email)}</div>' if inv.client_email else ''}
      </div>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:14px 16px;">
        <div style="font-size:10px;font-weight:800;text-transform:uppercase;color:#64748b;margin-bottom:6px;">{lbl("Bank & Payment Details", "საბანკო რეკვიზიტები")}</div>
        <div style="font-size:12px;color:#0f172a;"><strong>{bank_name}</strong></div>
        <div style="font-size:12px;color:#475569;margin-top:3px;font-family:monospace;">IBAN ({inv.currency}): <strong>{chosen_iban}</strong></div>
        <div style="font-size:12px;color:#475569;font-family:monospace;">SWIFT / BIC: <strong>{swift}</strong></div>
      </div>
    </div>

    <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:24px;">
      <thead>
        <tr style="background:#f1f5f9;text-align:left;font-size:11px;text-transform:uppercase;color:#475569;">
          <th style="padding:10px 8px;">#</th>
          <th style="padding:10px 8px;">{lbl("Description", "აღწერა")}</th>
          <th style="padding:10px 8px;text-align:right;">{lbl("Qty", "რაოდ.")}</th>
          <th style="padding:10px 8px;text-align:right;">{lbl("Unit Price", "ერთ. ფასი")}</th>
          <th style="padding:10px 8px;text-align:right;">{lbl("Total", "ჯამი")}</th>
        </tr>
      </thead>
      <tbody>{''.join(rows_html)}</tbody>
    </table>

    <div style="display:flex;justify-content:flex-end;">
      <div style="width:280px;font-size:13px;">
        <div style="display:flex;justify-content:space-between;padding:6px 0;color:#475569;">
          <span>{lbl("Subtotal", "ქვეჯამი")}</span>
          <strong style="font-family:monospace;">{inv.currency} {inv.subtotal:.2f}</strong>
        </div>
        <div style="display:flex;justify-content:space-between;padding:6px 0;color:#475569;">
          <span>{lbl(f"VAT ({inv.vat_rate_pct:.0f}%)", f"დღგ ({inv.vat_rate_pct:.0f}%)")}</span>
          <strong style="font-family:monospace;">{inv.currency} {inv.vat_amount:.2f}</strong>
        </div>
        <div style="display:flex;justify-content:space-between;padding:10px 0;margin-top:6px;border-top:2px solid #0f172a;font-size:17px;font-weight:800;">
          <span>{lbl("Total Due", "სულ გადასახდელი")}</span>
          <span style="font-family:monospace;color:#059669;">{inv.currency} {inv.total_amount:.2f}</span>
        </div>
      </div>
    </div>

    {f'<div style="margin-top:24px;padding:12px 14px;border-radius:10px;background:#f8fafc;border:1px solid #e2e8f0;font-size:12px;color:#475569;"><strong>{lbl("Notes", "შენიშვნა")}:</strong> {html_esc(inv.notes)}</div>' if inv.notes else ''}

    <div style="margin-top:28px;padding-top:14px;border-top:1px solid #e2e8f0;font-size:11px;color:#64748b;display:flex;justify-content:space-between;">
      <span>{lbl("Official NBG exchange rate on payment date applies for GEL tax reporting.", "ლარში საგადასახადო აღრიცხვისთვის გამოიყენება გადახდის დღის სებ-ის ოფიციალური კურსი.")}</span>
      <span>Financinio Accounting</span>
    </div>
  </div>
</body>
</html>"""


async def send_client_invoice_email(db: AsyncSession, user: User, invoice_id: UUID) -> dict[str, Any]:
    inv = await db.scalar(
        select(ClientInvoice).where(ClientInvoice.id == invoice_id, ClientInvoice.user_id == user.id)
    )
    if inv is None:
        raise ValueError("Invoice not found.")
    if not inv.client_email:
        raise ValueError("Add a client email address on this invoice before sending.")

    settings = await get_or_create_tax_settings(db, user)
    app_settings = get_settings()
    seller = settings.business_name or user.full_name or user.email
    iban = (
        (settings.iban_usd if inv.currency == "USD" else settings.iban_eur if inv.currency == "EUR" else settings.iban_gel)
        or settings.iban_gel
        or "Provided on invoice"
    )
    body_html = f"""
      <p style="margin:0 0 14px 0;font-size:14px;color:#cbd5e1;line-height:1.6;">
        Hello <strong style="color:#ffffff;">{html_esc(inv.client_name)}</strong>,
      </p>
      <p style="margin:0 0 16px 0;font-size:14px;color:#cbd5e1;line-height:1.6;">
        Please find invoice <strong style="color:#34d399;">{html_esc(inv.invoice_number)}</strong> from
        <strong style="color:#ffffff;">{html_esc(seller)}</strong> due on
        <strong style="color:#ffffff;">{inv.due_date.isoformat()}</strong>.
      </p>
      <div style="padding:16px;background:#020617;border:1px solid #1e293b;border-radius:12px;margin-bottom:16px;">
        <div style="font-size:12px;color:#94a3b8;">Total Amount Due / სულ გადასახდელი</div>
        <div style="font-size:24px;font-weight:800;color:#34d399;font-family:monospace;margin-top:4px;">{inv.currency} {inv.total_amount:.2f}</div>
        <div style="font-size:12px;color:#cbd5e1;margin-top:8px;">
          Bank: {html_esc(settings.bank_name or 'Georgian Bank')} · IBAN: <strong>{html_esc(iban)}</strong>
          {f' · SWIFT: <strong>{html_esc(settings.swift_code)}</strong>' if settings.swift_code else ''}
        </div>
      </div>
    """
    subject = f"Invoice {inv.invoice_number} from {seller} ({inv.currency} {inv.total_amount:.2f})"
    full_html = _wrap_email_shell(
        badge="Invoice / ინვოისი",
        title=f"Invoice {inv.invoice_number}",
        subtitle=f"From {seller} · Due {inv.due_date.isoformat()}",
        preheader=subject,
        body_html=body_html,
        frontend_url=app_settings.frontend_url,
    )

    sent_ok, resend_id, detail = await send_via_resend(
        to_email=inv.client_email, subject=subject, html_body=full_html
    )
    if inv.status == "draft":
        inv.status = "sent"
        await db.commit()
        await db.refresh(inv)
    return {
        "sent": sent_ok,
        "resend_email_id": resend_id,
        "detail": detail,
        "invoice": _serialize_invoice(inv),
    }


async def mark_invoice_paid(
    db: AsyncSession,
    user: User,
    invoice_id: UUID,
    *,
    paid_date: date | None = None,
    account_id: UUID | None = None,
) -> dict[str, Any]:
    inv = await db.scalar(
        select(ClientInvoice).where(ClientInvoice.id == invoice_id, ClientInvoice.user_id == user.id)
    )
    if inv is None:
        raise ValueError("Invoice not found.")

    pay_day = paid_date or date.today()
    inv.status = "paid"
    inv.paid_at = pay_day

    # Auto-create 1% IE TaxIncomeEntry with exact official NBG payment-date rate
    settings = await get_or_create_tax_settings(db, user)
    tax_entry_id = inv.tax_income_entry_id
    if tax_entry_id is None:
        nbg_rate, _ = await fetch_nbg_rate_for_date(inv.currency, pay_day)
        gel_amt = (inv.total_amount * nbg_rate).quantize(Decimal("0.01"))
        tax_due = (gel_amt * settings.tax_rate_pct / Decimal("100")).quantize(Decimal("0.01"))

        tx_id: UUID | None = None
        if account_id is not None:
            acc = await db.scalar(
                select(Account).where(Account.id == account_id, Account.user_id == user.id)
            )
            if acc is not None:
                fp = compute_transaction_fingerprint(
                    acc.id, pay_day, inv.total_amount, "inflow", f"{inv.invoice_number} {inv.client_name}"
                )
                tx = Transaction(
                    user_id=user.id,
                    account_id=acc.id,
                    amount=inv.total_amount,
                    currency=inv.currency,
                    base_amount=gel_amt if user.base_currency.upper() == "GEL" else inv.total_amount,
                    fx_rate=nbg_rate if user.base_currency.upper() == "GEL" else Decimal("1.000000"),
                    direction="inflow",
                    occurred_at=pay_day,
                    merchant_raw=f"Invoice {inv.invoice_number} — {inv.client_name}",
                    merchant_clean=inv.client_name[:160],
                    description=f"Paid client invoice {inv.invoice_number}",
                    fingerprint=fp,
                    is_business=True,
                )
                db.add(tx)
                await db.flush()
                tx_id = tx.id
                await recalculate_account_balance(db, acc)

        entry = TaxIncomeEntry(
            user_id=user.id,
            transaction_id=tx_id,
            received_date=pay_day,
            client_name=inv.client_name[:160],
            invoice_ref=inv.invoice_number[:80],
            amount=inv.total_amount,
            currency=inv.currency,
            nbg_rate=nbg_rate,
            gel_amount=gel_amt,
            tax_rate_pct=settings.tax_rate_pct,
            tax_due_gel=tax_due,
            is_declared=False,
            is_georgian_source=inv.is_georgian_client,
            notes=f"Auto-logged from Client Invoice {inv.invoice_number}",
        )
        db.add(entry)
        await db.flush()
        inv.tax_income_entry_id = entry.id

    await db.commit()
    await db.refresh(inv)
    return {"ok": True, "invoice": _serialize_invoice(inv)}


# --- 3. Business vs Personal P&L + Auto-Tag SaaS + Georgian Tax Regime Comparator ---


async def auto_tag_business_expenses(db: AsyncSession, user: User) -> dict[str, Any]:
    """Scan outflow transactions and auto-tag recognizable business SaaS / cloud / ad spend."""
    txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
            )
        )
    ).all()

    tagged_business = 0
    tagged_reverse_vat = 0
    for tx in txs:
        haystack = f"{tx.merchant_clean} {tx.merchant_raw} {tx.description or ''}".lower()
        if any(p in haystack for p in _FOREIGN_B2B_SAAS_PATTERNS):
            if not tx.is_business:
                tx.is_business = True
                tagged_business += 1
            if not tx.is_reverse_charge_vat:
                tx.is_reverse_charge_vat = True
                tagged_reverse_vat += 1
        elif any(p in haystack for p in _LOCAL_BUSINESS_PATTERNS):
            if not tx.is_business:
                tx.is_business = True
                tagged_business += 1

    if tagged_business or tagged_reverse_vat:
        await db.commit()

    return {
        "scanned_transactions": len(txs),
        "newly_tagged_business": tagged_business,
        "newly_tagged_reverse_charge_vat": tagged_reverse_vat,
    }


async def compute_pnl_and_regime_comparison(
    db: AsyncSession,
    user: User,
    *,
    year: int | None = None,
    month: int | None = None,
) -> dict[str, Any]:
    """Compute Business P&L (in GEL) & live Georgian Tax Regime Comparator."""
    target_year = year or date.today().year
    start_d = date(target_year, month, 1) if month else date(target_year, 1, 1)
    if month:
        next_m = 1 if month == 12 else month + 1
        next_y = target_year + 1 if month == 12 else target_year
        end_d = date(next_y, next_m, 1) - timedelta(days=1)
    else:
        end_d = date(target_year, 12, 31)

    settings = await get_or_create_tax_settings(db, user)
    gel_map, _, _, _ = await _get_gel_rate_map()

    ie_entries = (
        await db.scalars(
            select(TaxIncomeEntry).where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= start_d,
                TaxIncomeEntry.received_date <= end_d,
            )
        )
    ).all()
    gross_revenue_gel = sum((e.gel_amount for e in ie_entries), Decimal("0.00"))

    cats = {
        c.id: c.name
        for c in (await db.scalars(select(Category).where(Category.user_id == user.id))).all()
    }
    txs = (
        await db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_transfer.is_(False),
                Transaction.parent_transaction_id.is_(None),
                Transaction.occurred_at >= start_d,
                Transaction.occurred_at <= end_d,
            )
        )
    ).all()

    biz_exp_gel = Decimal("0.00")
    personal_exp_gel = Decimal("0.00")
    biz_by_cat: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    biz_tx_count = 0

    for tx in txs:
        val_gel = _to_gel(tx, gel_map)
        if tx.is_business:
            biz_exp_gel += val_gel
            cat_name = cats.get(tx.category_id, "Business Operating") if tx.category_id else "Business Operating"
            biz_by_cat[cat_name] += val_gel
            biz_tx_count += 1
        else:
            personal_exp_gel += val_gel

    net_profit_gel = (gross_revenue_gel - biz_exp_gel).quantize(Decimal("0.01"))
    margin_pct = (
        round(float((net_profit_gel / gross_revenue_gel) * Decimal("100")), 1)
        if gross_revenue_gel > 0
        else 0.0
    )

    # Side-by-side Georgian Tax Regime Comparator
    # 1) 1% IE Small Business (1% up to 500k GEL; 3% on excess)
    cap = settings.annual_threshold_gel
    if gross_revenue_gel <= cap:
        ie_1pct_tax = (gross_revenue_gel * Decimal("0.01")).quantize(Decimal("0.01"))
    else:
        ie_1pct_tax = (
            cap * Decimal("0.01") + (gross_revenue_gel - cap) * Decimal("0.03")
        ).quantize(Decimal("0.01"))

    # 2) Standard 20% IE on Net Profit
    taxable_profit = max(Decimal("0.00"), net_profit_gel)
    ie_20pct_tax = (taxable_profit * Decimal("0.20")).quantize(Decimal("0.01"))

    # 3) LLC / შპს Estonian Model: 0% retained; when distributed: 15% CIT (grossed up 15/85) + 5% dividend ≈ 19.25%
    llc_distributed_tax = (taxable_profit * Decimal("0.1925")).quantize(Decimal("0.01"))

    regimes = [
        {
            "key": "ie_1pct",
            "name": "1% IE Small Business (მცირე ბიზნესი)",
            "tax_gel": f"{ie_1pct_tax:.2f}",
            "effective_rate_pct": round(float((ie_1pct_tax / gross_revenue_gel) * 100), 2)
            if gross_revenue_gel > 0
            else 1.0,
            "net_after_tax_gel": f"{(net_profit_gel - ie_1pct_tax):.2f}",
            "note": "1% on gross turnover up to ₾500,000/yr (3% above cap). Best when expenses are <95% of revenue.",
        },
        {
            "key": "ie_20pct",
            "name": "20% Standard IE (Net Profit)",
            "tax_gel": f"{ie_20pct_tax:.2f}",
            "effective_rate_pct": round(float((ie_20pct_tax / gross_revenue_gel) * 100), 2)
            if gross_revenue_gel > 0
            else 0.0,
            "net_after_tax_gel": f"{(net_profit_gel - ie_20pct_tax):.2f}",
            "note": "20% only on net profit after deducting documented business costs. Wins only when expenses exceed ~95% of revenue.",
        },
        {
            "key": "llc_estonian",
            "name": "LLC / შპს (Estonian Model)",
            "tax_gel": f"{llc_distributed_tax:.2f}",
            "effective_rate_pct": round(float((llc_distributed_tax / gross_revenue_gel) * 100), 2)
            if gross_revenue_gel > 0
            else 0.0,
            "net_after_tax_gel": f"{(net_profit_gel - llc_distributed_tax):.2f}",
            "note": "0% tax while profit stays reinvested in the company; ~19.25% combined (15% CIT + 5% dividend) upon payout.",
        },
    ]

    cheapest = min(regimes, key=lambda r: Decimal(r["tax_gel"]))
    expense_breakdown = [
        {
            "category": k,
            "amount_gel": f"{v:.2f}",
            "share_pct": round(float((v / biz_exp_gel) * 100), 1) if biz_exp_gel > 0 else 0.0,
        }
        for k, v in sorted(biz_by_cat.items(), key=lambda x: x[1], reverse=True)
    ]

    return {
        "year": target_year,
        "month": month,
        "gross_revenue_gel": f"{gross_revenue_gel:.2f}",
        "business_expenses_gel": f"{biz_exp_gel:.2f}",
        "personal_expenses_gel": f"{personal_exp_gel:.2f}",
        "net_profit_gel": f"{net_profit_gel:.2f}",
        "profit_margin_pct": margin_pct,
        "business_tx_count": biz_tx_count,
        "expense_breakdown": expense_breakdown,
        "regime_comparison": regimes,
        "recommended_regime": cheapest["key"],
    }


# --- 4. Georgia 100,000 GEL Rolling 12-Month VAT Radar & 18% Reverse-Charge VAT ---


async def compute_vat_and_reverse_charge_radar(db: AsyncSession, user: User) -> dict[str, Any]:
    """Track rolling 12-month Georgian-source VAT cap (100k GEL) + 18% Reverse-Charge VAT on foreign B2B."""
    today = date.today()
    rolling_start = today - timedelta(days=365)
    month_start = date(today.year, today.month, 1)
    year_start = date(today.year, 1, 1)

    settings = await get_or_create_tax_settings(db, user)
    gel_map, _, _, _ = await _get_gel_rate_map()

    rolling_entries = (
        await db.scalars(
            select(TaxIncomeEntry).where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= rolling_start,
                TaxIncomeEntry.received_date <= today,
            )
        )
    ).all()

    domestic_12m_gel = Decimal("0.00")
    export_12m_gel = Decimal("0.00")
    for e in rolling_entries:
        if e.is_georgian_source:
            domestic_12m_gel += e.gel_amount
        else:
            export_12m_gel += e.gel_amount

    # Also include synced RS.ge seller invoices not already covered if higher
    rs_seller_docs = (
        await db.scalars(
            select(RsGeDocumentLink).where(
                RsGeDocumentLink.user_id == user.id,
                RsGeDocumentLink.doc_kind == "invoice",
                RsGeDocumentLink.direction == "seller",
                RsGeDocumentLink.doc_date >= rolling_start,
            )
        )
    ).all()
    rs_seller_12m = sum((d.amount_gel for d in rs_seller_docs), Decimal("0.00"))
    taxable_domestic_12m = max(domestic_12m_gel, rs_seller_12m).quantize(Decimal("0.01"))

    vat_cap = settings.vat_threshold_gel
    vat_pct = round(float((taxable_domestic_12m / vat_cap) * Decimal("100")), 2) if vat_cap > 0 else 0.0
    vat_remaining = max(Decimal("0.00"), vat_cap - taxable_domestic_12m).quantize(Decimal("0.01"))

    # 18% Reverse-Charge VAT on foreign B2B SaaS/Ads
    rc_txs = (
        await db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_reverse_charge_vat.is_(True),
                Transaction.occurred_at >= year_start,
            )
            .order_by(Transaction.occurred_at.desc())
        )
    ).all()

    rc_month_base = Decimal("0.00")
    rc_ytd_base = Decimal("0.00")
    rc_items: list[dict[str, Any]] = []
    for tx in rc_txs:
        val_gel = _to_gel(tx, gel_map)
        vat_18 = (val_gel * Decimal("0.18")).quantize(Decimal("0.01"))
        rc_ytd_base += val_gel
        if tx.occurred_at >= month_start:
            rc_month_base += val_gel
        rc_items.append(
            {
                "transaction_id": str(tx.id),
                "date": tx.occurred_at.isoformat(),
                "vendor": tx.merchant_clean,
                "native_amount": f"{tx.amount:.2f}",
                "currency": tx.currency,
                "gel_amount": f"{val_gel:.2f}",
                "reverse_vat_18_gel": f"{vat_18:.2f}",
            }
        )

    rc_month_vat = (rc_month_base * Decimal("0.18")).quantize(Decimal("0.01"))
    rc_ytd_vat = (rc_ytd_base * Decimal("0.18")).quantize(Decimal("0.01"))

    return {
        "rolling_window_start": rolling_start.isoformat(),
        "rolling_window_end": today.isoformat(),
        "vat_threshold_gel": f"{vat_cap:.2f}",
        "domestic_taxable_12m_gel": f"{taxable_domestic_12m:.2f}",
        "foreign_export_12m_gel": f"{export_12m_gel:.2f}",
        "vat_threshold_pct": vat_pct,
        "vat_remaining_gel": f"{vat_remaining:.2f}",
        "vat_alert_level": "critical" if vat_pct >= 95 else ("warning" if vat_pct >= 80 else "safe"),
        "reverse_charge_month_base_gel": f"{rc_month_base:.2f}",
        "reverse_charge_month_vat_gel": f"{rc_month_vat:.2f}",
        "reverse_charge_ytd_base_gel": f"{rc_ytd_base:.2f}",
        "reverse_charge_ytd_vat_gel": f"{rc_ytd_vat:.2f}",
        "reverse_charge_items": rc_items[:25],
    }


# --- 2. 1-Click Monthly Accountant Pack (Excel .xlsx + ZIP + Email to Accountant) ---


async def generate_accountant_pack_xlsx(
    db: AsyncSession,
    user: User,
    *,
    year: int,
    month: int | None = None,
) -> bytes:
    """Build a 4-sheet formatted Excel (.xlsx) workbook ready to hand to a Georgian accountant."""
    start_d = date(year, month, 1) if month else date(year, 1, 1)
    if month:
        next_m = 1 if month == 12 else month + 1
        next_y = year + 1 if month == 12 else year
        end_d = date(next_y, next_m, 1) - timedelta(days=1)
        period_label = start_d.strftime("%B %Y")
    else:
        end_d = date(year, 12, 31)
        period_label = f"Full Year {year}"

    settings = await get_or_create_tax_settings(db, user)
    pnl = await compute_pnl_and_regime_comparison(db, user, year=year, month=month)
    vat = await compute_vat_and_reverse_charge_radar(db, user)
    gel_map, _, _, _ = await _get_gel_rate_map()

    ie_entries = (
        await db.scalars(
            select(TaxIncomeEntry)
            .where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= start_d,
                TaxIncomeEntry.received_date <= end_d,
            )
            .order_by(TaxIncomeEntry.received_date.asc())
        )
    ).all()

    biz_txs = (
        await db.scalars(
            select(Transaction)
            .where(
                Transaction.user_id == user.id,
                Transaction.direction == "outflow",
                Transaction.is_business.is_(True),
                Transaction.occurred_at >= start_d,
                Transaction.occurred_at <= end_d,
            )
            .order_by(Transaction.occurred_at.asc())
        )
    ).all()

    rs_docs = (
        await db.scalars(
            select(RsGeDocumentLink)
            .where(RsGeDocumentLink.user_id == user.id)
            .order_by(RsGeDocumentLink.doc_date.desc().nulls_last())
        )
    ).all()

    wb = Workbook()
    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=11)
    bold_font = Font(bold=True)

    def _style_header(ws: Any, cols: list[str]) -> None:
        ws.append(cols)
        for col_idx in range(1, len(cols) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left")

    # Sheet 1: Executive Summary & P&L
    ws1 = wb.active
    ws1.title = "Summary & PnL"
    _style_header(ws1, ["Metric", "Value (GEL / %)", "Notes"])
    summary_rows = [
        ("Taxpayer / Business", settings.business_name or user.full_name or user.email, f"TIN: {settings.taxpayer_id or 'N/A'}"),
        ("Reporting Period", period_label, f"{start_d.isoformat()} to {end_d.isoformat()}"),
        ("Tax Regime", settings.regime, f"Configured rate: {settings.tax_rate_pct}%"),
        ("Gross Taxable Revenue (GEL)", pnl["gross_revenue_gel"], f"{len(ie_entries)} income receipts"),
        ("Business Operating Expenses (GEL)", pnl["business_expenses_gel"], f"{pnl['business_tx_count']} tagged business outflows"),
        ("Net Business Profit (GEL)", pnl["net_profit_gel"], f"Profit Margin: {pnl['profit_margin_pct']}%"),
        ("1% IE Small Business Tax Estimate (GEL)", pnl["regime_comparison"][0]["tax_gel"], "Due 15th of following month on RS.ge"),
        ("Rolling 12m Domestic VAT Turnover (GEL)", vat["domestic_taxable_12m_gel"], f"{vat['vat_threshold_pct']}% of ₾{vat['vat_threshold_gel']} VAT cap"),
        ("YTD 18% Reverse-Charge VAT (GEL)", vat["reverse_charge_ytd_vat_gel"], f"Foreign B2B base: ₾{vat['reverse_charge_ytd_base_gel']}"),
    ]
    for r in summary_rows:
        ws1.append(list(r))
    ws1.column_dimensions["A"].width = 38
    ws1.column_dimensions["B"].width = 24
    ws1.column_dimensions["C"].width = 48

    # Sheet 2: Income & Official NBG Rates
    ws2 = wb.create_sheet("Income & NBG Rates")
    _style_header(
        ws2,
        [
            "Received Date",
            "Client",
            "Invoice Ref",
            "Amount",
            "Currency",
            "NBG Rate (Payment Date)",
            "GEL Turnover",
            "Tax Rate %",
            "Tax Due (GEL)",
            "Georgian Source (VAT)",
            "Declared on RS.ge",
        ],
    )
    for e in ie_entries:
        ws2.append(
            [
                e.received_date.isoformat(),
                e.client_name,
                e.invoice_ref or "",
                float(e.amount),
                e.currency,
                float(e.nbg_rate),
                float(e.gel_amount),
                float(e.tax_rate_pct),
                float(e.tax_due_gel),
                "Yes" if e.is_georgian_source else "No (Export)",
                "Yes" if e.is_declared else "Pending",
            ]
        )

    # Sheet 3: Business Expenses & Reverse-Charge VAT
    ws3 = wb.create_sheet("Business Expenses")
    _style_header(
        ws3,
        [
            "Date",
            "Vendor",
            "Native Amount",
            "Currency",
            "Approx GEL",
            "Reverse-Charge VAT (18%)",
            "Est. 18% VAT (GEL)",
            "Notes",
        ],
    )
    for tx in biz_txs:
        gel_v = _to_gel(tx, gel_map)
        rc_vat = (gel_v * Decimal("0.18")).quantize(Decimal("0.01")) if tx.is_reverse_charge_vat else Decimal("0.00")
        ws3.append(
            [
                tx.occurred_at.isoformat(),
                tx.merchant_clean,
                float(tx.amount),
                tx.currency,
                float(gel_v),
                "Yes (Foreign B2B)" if tx.is_reverse_charge_vat else "No",
                float(rc_vat),
                tx.notes or tx.description or "",
            ]
        )

    # Sheet 4: RS.ge Invoices & WayBills
    ws4 = wb.create_sheet("RS.ge Documents")
    _style_header(
        ws4,
        [
            "Kind",
            "Direction",
            "RS.ge Doc #",
            "Date",
            "Counterparty",
            "Counterparty TIN",
            "Amount (GEL)",
            "Status",
            "Matched to Bank Tx",
        ],
    )
    for d in rs_docs:
        ws4.append(
            [
                d.doc_kind.upper(),
                d.direction.upper(),
                d.doc_number or d.rs_doc_id,
                d.doc_date.isoformat() if d.doc_date else "",
                d.counterparty_name or "",
                d.counterparty_tin or "",
                float(d.amount_gel),
                d.status_label or d.status_code or "",
                "Matched" if d.transaction_id else "Unlinked",
            ]
        )
    for sheet in (ws2, ws3, ws4):
        for col_letter in ("A", "B", "C", "D", "E", "F", "G", "H"):
            sheet.column_dimensions[col_letter].width = 18
    ws1["A1"].font = bold_font

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def generate_accountant_pack_zip(
    db: AsyncSession,
    user: User,
    *,
    year: int,
    month: int | None = None,
) -> bytes:
    """Package the 4-sheet Excel workbook + RS.ge CSV + Accountant README into a 1-click ZIP."""
    xlsx_bytes = await generate_accountant_pack_xlsx(db, user, year=year, month=month)
    start_d = date(year, month, 1) if month else date(year, 1, 1)
    if month:
        next_m = 1 if month == 12 else month + 1
        next_y = year + 1 if month == 12 else year
        end_d = date(next_y, next_m, 1) - timedelta(days=1)
        tag = f"{year}_{month:02d}"
    else:
        end_d = date(year, 12, 31)
        tag = f"{year}_full"

    ie_entries = (
        await db.scalars(
            select(TaxIncomeEntry)
            .where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= start_d,
                TaxIncomeEntry.received_date <= end_d,
            )
            .order_by(TaxIncomeEntry.received_date.asc())
        )
    ).all()

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(
        ["received_date", "client_name", "invoice_ref", "amount", "currency", "nbg_rate", "gel_amount", "tax_due_gel", "is_georgian_source", "is_declared"]
    )
    for e in ie_entries:
        writer.writerow(
            [
                e.received_date.isoformat(),
                e.client_name,
                e.invoice_ref or "",
                f"{e.amount:.2f}",
                e.currency,
                f"{e.nbg_rate:.6f}",
                f"{e.gel_amount:.2f}",
                f"{e.tax_due_gel:.2f}",
                "yes" if e.is_georgian_source else "no",
                "yes" if e.is_declared else "no",
            ]
        )

    readme = (
        f"Financinio Georgian Accountant Pack ({tag})\n"
        f"Generated: {utcnow().isoformat()}\n\n"
        "Included files:\n"
        f"1. Financinio_Accountant_Pack_{tag}.xlsx  (4 sheets: Summary & PnL, Income & NBG Rates, Business Expenses, RS.ge Documents)\n"
        f"2. RS_ge_IE_Income_{tag}.csv              (Flat CSV ready for RS.ge declaration reconciliation)\n"
    )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"Financinio_Accountant_Pack_{tag}.xlsx", xlsx_bytes)
        zf.writestr(f"RS_ge_IE_Income_{tag}.csv", csv_buf.getvalue().encode("utf-8-sig"))
        zf.writestr("README_Accountant.txt", readme.encode("utf-8"))
    return zbuf.getvalue()


async def email_accountant_pack(
    db: AsyncSession,
    user: User,
    *,
    year: int,
    month: int | None = None,
    recipient_email: str | None = None,
) -> dict[str, Any]:
    settings = await get_or_create_tax_settings(db, user)
    to_email = (recipient_email or settings.accountant_email or "").strip()
    if not to_email:
        raise ValueError("Set your accountant's email address first.")

    pnl = await compute_pnl_and_regime_comparison(db, user, year=year, month=month)
    vat = await compute_vat_and_reverse_charge_radar(db, user)
    app_settings = get_settings()
    period_str = date(year, month, 1).strftime("%B %Y") if month else f"Year {year}"
    client_label = settings.business_name or user.full_name or user.email

    body_html = f"""
      <p style="margin:0 0 14px 0;font-size:14px;color:#cbd5e1;line-height:1.6;">
        Monthly Accounting &amp; RS.ge Summary for <strong style="color:#ffffff;">{html_esc(client_label)}</strong>
        (TIN: <strong>{html_esc(settings.taxpayer_id or 'N/A')}</strong>) — <strong>{period_str}</strong>.
      </p>
      <table style="width:100%;border-collapse:collapse;font-size:13px;background:#020617;border:1px solid #1e293b;border-radius:12px;">
        <tr><td style="padding:10px 14px;color:#94a3b8;border-bottom:1px solid #1e293b;">Gross Taxable Turnover (GEL, NBG payment-date)</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#ffffff;font-family:monospace;border-bottom:1px solid #1e293b;">₾{pnl['gross_revenue_gel']}</td></tr>
        <tr><td style="padding:10px 14px;color:#94a3b8;border-bottom:1px solid #1e293b;">Business Operating Expenses (GEL)</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#ffffff;font-family:monospace;border-bottom:1px solid #1e293b;">₾{pnl['business_expenses_gel']}</td></tr>
        <tr><td style="padding:10px 14px;color:#94a3b8;border-bottom:1px solid #1e293b;">Net Business Profit (GEL)</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#34d399;font-family:monospace;border-bottom:1px solid #1e293b;">₾{pnl['net_profit_gel']}</td></tr>
        <tr><td style="padding:10px 14px;color:#94a3b8;border-bottom:1px solid #1e293b;">Est. 1% IE Turnover Tax (GEL)</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#fbbf24;font-family:monospace;border-bottom:1px solid #1e293b;">₾{pnl['regime_comparison'][0]['tax_gel']}</td></tr>
        <tr><td style="padding:10px 14px;color:#94a3b8;border-bottom:1px solid #1e293b;">Rolling 12m Domestic VAT Turnover</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#38bdf8;font-family:monospace;border-bottom:1px solid #1e293b;">₾{vat['domestic_taxable_12m_gel']} ({vat['vat_threshold_pct']}%)</td></tr>
        <tr><td style="padding:10px 14px;color:#94a3b8;">Est. 18% Reverse-Charge VAT (YTD Foreign B2B)</td><td style="padding:10px 14px;text-align:right;font-weight:700;color:#fb7185;font-family:monospace;">₾{vat['reverse_charge_ytd_vat_gel']}</td></tr>
      </table>
    """
    subject = f"Accountant Pack — {client_label} ({period_str})"
    html = _wrap_email_shell(
        badge="Monthly Accountant Pack",
        title=f"Accounting Summary · {period_str}",
        subtitle=f"{client_label} · Prepared via Financinio",
        preheader=subject,
        body_html=body_html,
        frontend_url=app_settings.frontend_url,
    )
    sent_ok, resend_id, detail = await send_via_resend(
        to_email=to_email, subject=subject, html_body=html
    )
    return {"sent": sent_ok, "recipient": to_email, "resend_email_id": resend_id, "detail": detail}


# --- 5. Georgian Tax Compliance Calendar & Filing Archive ---


async def get_compliance_calendar(
    db: AsyncSession,
    user: User,
    *,
    year: int | None = None,
) -> dict[str, Any]:
    target_year = year or date.today().year
    today = date.today()

    # Check annual income for Georgia's >40,000 GEL Property Tax trigger
    ie_entries = (
        await db.scalars(
            select(TaxIncomeEntry).where(
                TaxIncomeEntry.user_id == user.id,
                TaxIncomeEntry.received_date >= date(target_year, 1, 1),
                TaxIncomeEntry.received_date <= date(target_year, 12, 31),
            )
        )
    ).all()
    ytd_income_gel = sum((e.gel_amount for e in ie_entries), Decimal("0.00"))
    by_month_tax: dict[int, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for e in ie_entries:
        by_month_tax[e.received_date.month] += e.tax_due_gel

    saved_rows = (
        await db.scalars(
            select(TaxFilingChecklist).where(TaxFilingChecklist.user_id == user.id)
        )
    ).all()
    saved_map = {r.period_key: r for r in saved_rows}

    # Build Georgian statutory compliance deadlines for `target_year`
    templates: list[dict[str, Any]] = []
    for m in range(1, 13):
        due_m = 1 if m == 12 else m + 1
        due_y = target_year + 1 if m == 12 else target_year
        period_label = date(target_year, m, 1).strftime("%B %Y")
        templates.append(
            {
                "period_key": f"ie_1pct:{target_year:04d}-{m:02d}",
                "filing_type": "ie_1pct_monthly",
                "title": f"1% IE Small Business Declaration — {period_label}",
                "due_date": date(due_y, due_m, 15),
                "estimated_tax_gel": by_month_tax[m],
                "guidance": "File monthly 1% turnover declaration & any 18% reverse-charge VAT on eservices.rs.ge by the 15th.",
            }
        )

    templates.extend(
        [
            {
                "period_key": f"annual_income:{target_year}",
                "filing_type": "annual_income",
                "title": f"Annual Personal Income Tax Declaration ({target_year - 1} tax year)",
                "due_date": date(target_year, 3, 31),
                "estimated_tax_gel": Decimal("0.00"),
                "guidance": "Due March 31 for non-1% income (rental, foreign dividends/capital gains, non-exempt income).",
            },
            {
                "period_key": f"property_decl:{target_year}",
                "filing_type": "property_tax_decl",
                "title": f"Georgia Annual Property Tax Declaration ({target_year})",
                "due_date": date(target_year, 11, 1),
                "estimated_tax_gel": Decimal("0.00"),
                "guidance": (
                    "Required by Nov 1 if annual household Georgian income exceeds ₾40,000 and you own real estate or vehicles in Georgia."
                ),
            },
            {
                "period_key": f"property_pay:{target_year}",
                "filing_type": "property_tax_pay",
                "title": f"Georgia Property Tax Payment Deadline ({target_year})",
                "due_date": date(target_year, 11, 15),
                "estimated_tax_gel": Decimal("0.00"),
                "guidance": "Pay assessed property tax on RS.ge by November 15 to avoid daily late-payment penalties.",
            },
        ]
    )

    items: list[dict[str, Any]] = []
    filed_count = 0
    overdue_count = 0
    for tpl in templates:
        rec = saved_map.get(tpl["period_key"])
        status_val = rec.status if rec else "upcoming"
        due_d: date = tpl["due_date"]
        is_overdue = status_val == "upcoming" and due_d < today
        if status_val == "filed":
            filed_count += 1
        if is_overdue:
            overdue_count += 1
        items.append(
            {
                "period_key": tpl["period_key"],
                "filing_type": tpl["filing_type"],
                "title": tpl["title"],
                "due_date": due_d.isoformat(),
                "days_until_due": (due_d - today).days,
                "is_overdue": is_overdue,
                "status": status_val,
                "filed_at": rec.filed_at.isoformat() if rec and rec.filed_at else None,
                "rs_confirmation_number": rec.rs_confirmation_number if rec else None,
                "tax_amount_gel": f"{(rec.tax_amount_gel if rec and rec.tax_amount_gel > 0 else tpl['estimated_tax_gel']):.2f}",
                "vault_document_id": str(rec.vault_document_id) if rec and rec.vault_document_id else None,
                "notes": rec.notes if rec else None,
                "guidance": tpl["guidance"],
            }
        )

    items.sort(key=lambda x: x["due_date"])
    return {
        "year": target_year,
        "ytd_income_gel": f"{ytd_income_gel:.2f}",
        "property_tax_40k_applies": ytd_income_gel >= Decimal("40000.00"),
        "filed_count": filed_count,
        "overdue_count": overdue_count,
        "total_deadlines": len(items),
        "items": items,
    }


async def upsert_compliance_filing(
    db: AsyncSession,
    user: User,
    *,
    period_key: str,
    filing_type: str,
    title: str,
    due_date: date,
    status: str,
    rs_confirmation_number: str | None = None,
    tax_amount_gel: Decimal | None = None,
    vault_document_id: UUID | None = None,
    notes: str | None = None,
) -> dict[str, Any]:
    row = await db.scalar(
        select(TaxFilingChecklist).where(
            TaxFilingChecklist.user_id == user.id,
            TaxFilingChecklist.period_key == period_key,
        )
    )
    clean_status = status if status in ("upcoming", "filed", "not_applicable") else "upcoming"
    if row is None:
        row = TaxFilingChecklist(
            user_id=user.id,
            period_key=period_key[:48],
            filing_type=filing_type[:32],
            title=title[:180],
            due_date=due_date,
            status=clean_status,
            filed_at=utcnow() if clean_status == "filed" else None,
            rs_confirmation_number=rs_confirmation_number.strip()[:80] if rs_confirmation_number else None,
            tax_amount_gel=(tax_amount_gel or Decimal("0.00")).quantize(Decimal("0.01")),
            vault_document_id=vault_document_id,
            notes=notes.strip()[:500] if notes else None,
        )
        db.add(row)
    else:
        row.status = clean_status
        row.filed_at = utcnow() if clean_status == "filed" else None
        if rs_confirmation_number is not None:
            row.rs_confirmation_number = rs_confirmation_number.strip()[:80] or None
        if tax_amount_gel is not None:
            row.tax_amount_gel = tax_amount_gel.quantize(Decimal("0.01"))
        if vault_document_id is not None:
            row.vault_document_id = vault_document_id
        if notes is not None:
            row.notes = notes.strip()[:500] or None

    await db.commit()
    await db.refresh(row)
    return {
        "ok": True,
        "period_key": row.period_key,
        "status": row.status,
        "rs_confirmation_number": row.rs_confirmation_number,
        "tax_amount_gel": f"{row.tax_amount_gel:.2f}",
    }


# --- 6. Client Payment Split & Tax-Reserve Autopilot ("Owner's Safe Draw") ---


async def compute_payment_split(
    db: AsyncSession,
    user: User,
    *,
    amount: Decimal,
    currency: str = "USD",
) -> dict[str, Any]:
    settings = await get_or_create_tax_settings(db, user)
    ccy = currency.upper()[:3]
    nbg_rate, rate_src = await fetch_nbg_rate_for_date(ccy, date.today())
    gel_total = (amount * nbg_rate).quantize(Decimal("0.01"))

    tax_pct = settings.reserve_tax_pct
    ops_pct = settings.reserve_ops_pct
    sav_pct = settings.reserve_savings_pct
    draw_pct = max(Decimal("0.00"), Decimal("100.00") - tax_pct - ops_pct - sav_pct)

    def _bucket(label: str, key: str, pct: Decimal, color: str) -> dict[str, Any]:
        nat = (amount * pct / Decimal("100")).quantize(Decimal("0.01"))
        gel = (gel_total * pct / Decimal("100")).quantize(Decimal("0.01"))
        return {
            "key": key,
            "label": label,
            "pct": float(pct),
            "native_amount": f"{nat:.2f}",
            "gel_amount": f"{gel:.2f}",
            "color": color,
        }

    return {
        "input_amount": f"{amount:.2f}",
        "currency": ccy,
        "nbg_rate": f"{nbg_rate:.6f}",
        "rate_source": rate_src,
        "total_gel": f"{gel_total:.2f}",
        "buckets": [
            _bucket("RS.ge Tax Reserve", "tax_reserve", tax_pct, "amber"),
            _bucket("Business Ops & SaaS Buffer", "business_ops", ops_pct, "cyan"),
            _bucket("Emergency & Wealth Reserve", "wealth_savings", sav_pct, "indigo"),
            _bucket("Owner's Safe Personal Draw", "personal_draw", draw_pct, "emerald"),
        ],
    }


async def log_tax_reserve_transfer(
    db: AsyncSession,
    user: User,
    *,
    from_account_id: UUID,
    to_account_id: UUID,
    amount: Decimal,
    note: str = "RS.ge Tax Reserve Transfer",
) -> dict[str, Any]:
    if from_account_id == to_account_id:
        raise ValueError("Source and destination accounts must be different.")
    src = await db.scalar(
        select(Account).where(Account.id == from_account_id, Account.user_id == user.id)
    )
    dst = await db.scalar(
        select(Account).where(Account.id == to_account_id, Account.user_id == user.id)
    )
    if src is None or dst is None:
        raise ValueError("Selected account not found.")

    today = date.today()
    amt = amount.quantize(Decimal("0.01"))
    fp_out = compute_transaction_fingerprint(src.id, today, amt, "outflow", note)
    fp_in = compute_transaction_fingerprint(dst.id, today, amt, "inflow", note)

    tx_out = Transaction(
        user_id=user.id,
        account_id=src.id,
        amount=amt,
        currency=src.currency,
        base_amount=amt,
        fx_rate=Decimal("1.000000"),
        direction="outflow",
        occurred_at=today,
        merchant_raw=f"Transfer to {dst.name}",
        merchant_clean=f"Tax Reserve → {dst.name}",
        notes=note[:300],
        fingerprint=fp_out,
        is_transfer=True,
    )
    tx_in = Transaction(
        user_id=user.id,
        account_id=dst.id,
        amount=amt,
        currency=dst.currency,
        base_amount=amt,
        fx_rate=Decimal("1.000000"),
        direction="inflow",
        occurred_at=today,
        merchant_raw=f"Transfer from {src.name}",
        merchant_clean=f"Tax Reserve ← {src.name}",
        notes=note[:300],
        fingerprint=fp_in,
        is_transfer=True,
    )
    db.add(tx_out)
    db.add(tx_in)
    await db.flush()
    tx_out.transfer_peer_id = tx_in.id
    tx_in.transfer_peer_id = tx_out.id
    await recalculate_account_balance(db, src)
    await recalculate_account_balance(db, dst)
    await db.commit()
    return {
        "ok": True,
        "outflow_tx_id": str(tx_out.id),
        "inflow_tx_id": str(tx_in.id),
        "amount": f"{amt:.2f}",
        "currency": src.currency,
    }
